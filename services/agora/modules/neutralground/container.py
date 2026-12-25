"""ContainerGroundProvider: each Neutral Ground session is a host directory plus one sealed container per run.

Per run: a fresh container with no network, a read-only root filesystem, private tmpfs `/work`, `/tmp` and `/out`,
all capabilities dropped, no-new-privileges, a non-root user, CPU/memory/pids/nofile limits, the image pinned by
digest when configured, and each group's staged inputs bind-mounted read-only at `/in/a` and `/in/b`. PID 1 is
an idle keeper; the job runs via `exec` under a wall-clock timeout. What it mounts is a private snapshot of the staged
files (hard links, checked against the approved hashes), so nobody can swap a file under a running job. Afterwards only `/out` is read (as a tar
stream, parsed defensively: regular files only, no absolute or `..` paths, file-count and size caps) and the
files are HELD on the host under the session directory. They are never returned by `run`: the control plane
turns each one into a 2-of-2 export request and only a released export can be read (`read_output`).
The job's stdout/stderr are discarded (they could carry the other side's data). Destroy renames the session directory
first (so nothing can be added to it any more), force-removes every container of the session and deletes the files.
Every ground carries its own expiry (`EXPIRY_FILE`): `sweep_stale` deletes it when the control plane never did.

What this does NOT give (see README): the host operator (Agora) can still read staged inputs and memory. That
needs confidential-computing hardware with remote attestation, so `attested` is always False here.
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import shutil
import stat
import tarfile
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from agora.core.ids import new_id, utcnow

from .config import NgSettings
from .docker_client import ContainerSpec, DockerClient, DockerError, Mount

log = logging.getLogger("agora.neutralground")

SAFE_PART = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
SLOTS = ("a", "b")
LABEL = "agora.ng.ref"
ONESHOT_PREFIX = "ngjob"
WIPING_SUFFIX = ".wiping"
EXPIRY_FILE = "expires"
EXPIRY_GRACE_S = 86_400  # the control plane wipes at the session's expiry; this is only the backstop
MAX_PARALLEL_RUNS = 4  # per process: more jobs wait (RUN_SLOT_WAIT_S), so a few rooms cannot exhaust the host
RUN_SLOT_WAIT_S = 120


class GroundError(RuntimeError):
    pass


def safe_part(value: str, what: str) -> str:
    """One path component: `SAFE_PART` alone would also allow "." and ".." (and a trailing newline)."""
    if not isinstance(value, str) or not SAFE_PART.fullmatch(value) or value in (".", ".."):
        raise GroundError(f"bad {what}")
    return value


def safe_name(name: str) -> str:
    """A relative path of safe components (no '..', no absolute paths). Raises GroundError otherwise."""
    p = PurePosixPath(name.strip())
    parts = [x for x in p.parts if x not in ("", ".")]
    if not parts or p.is_absolute() or len(parts) > 8 or any(x == ".." or not SAFE_PART.fullmatch(x) for x in parts):
        raise GroundError("unsafe file name (use letters, digits, dot, dash and underscore; folders with /)")
    return "/".join(parts)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _mkdirs(base: Path, target: Path, mode: int) -> None:
    """Folders below an EXISTING base, one by one: unlike mkdir(parents=True) this cannot bring back a wiped ground."""
    at = base
    for part in target.relative_to(base).parts:
        at = at / part
        if not at.is_dir():
            at.mkdir()
            at.chmod(mode)


def _fits(outputs: list[dict], schema: dict) -> bool:
    files = schema.get("files")
    if files is not None and any(o["name"] not in files for o in outputs):
        return False
    cap = schema.get("max_total_bytes")
    return not (cap and sum(int(o["size"]) for o in outputs) > int(cap))


@dataclass
class ContainerGroundProvider:
    client: DockerClient
    settings: NgSettings = field(default_factory=NgSettings)
    name: str = "container"
    _slots: threading.BoundedSemaphore = field(default_factory=lambda: threading.BoundedSemaphore(MAX_PARALLEL_RUNS))

    # ---- paths -------------------------------------------------------------------------------------------
    def _root(self, ref: str) -> Path:
        return Path(self.settings.work_dir) / safe_part(ref, "ref")

    def _live_root(self, ref: str) -> Path:
        root = self._root(ref)
        if not root.is_dir():
            raise GroundError("ground not found (destroyed?)")
        return root

    # ---- GroundProvider ----------------------------------------------------------------------------------
    def provision(self, session_id: str, group_ids: list[str], ttl_days: int) -> dict:
        image = self.settings.image_ref()
        image_id = self.client.ensure_image(image, self.settings.pull_missing)
        # one-shot grounds get their own prefix so a crashed process's leftovers can be swept (sweep_stale)
        ref = new_id(ONESHOT_PREFIX if session_id.startswith("oneshot:") else "ng")
        root = self._root(ref)
        Path(self.settings.work_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
        root.mkdir(mode=0o700)
        for slot in SLOTS:
            d = root / "in" / slot
            d.mkdir(parents=True)
            d.chmod(0o755)  # the mount point itself; the container user only needs to read it
        (root / "held").mkdir(mode=0o700)
        (root / "runs").mkdir(mode=0o700)
        (root / EXPIRY_FILE).write_text(str(int(time.time()) + max(1, ttl_days) * 86_400 + EXPIRY_GRACE_S))
        return {"ref": ref, "endpoint": f"container://{ref}", "attested": False, "attestation": None,
                "image": image, "image_id": image_id}

    def destroy(self, ref: str) -> dict:
        """Idempotent: a crash half way is finished by the next call."""
        root = self._root(ref)
        doomed = root.with_name(ref + WIPING_SUFFIX)
        if root.exists() and not doomed.exists():
            root.rename(doomed)  # from here on no run can start, stage or hold anything under this ref
        removed = self.client.remove_labeled(f"{LABEL}={ref}")
        files = 0
        for d in (doomed, root):
            if d.exists():
                files += sum(1 for f in d.glob("in/*/**/*") if f.is_file()) \
                    + sum(1 for f in d.glob("held/*/**/*") if f.is_file())
                shutil.rmtree(d)
        removed += self.client.remove_labeled(f"{LABEL}={ref}")  # one that was starting while we renamed
        at = utcnow().isoformat()
        digest = _sha(f"container-destroy|{ref}|{at}|{len(removed)}|{files}".encode())
        return {"destroyed": not (root.exists() or doomed.exists()), "evidence": {
            "provider": self.name, "at": at, "containers_removed": len(removed), "files_deleted": files,
            "digest": digest, "note": "files unlinked, not securely overwritten"}}

    # ---- runnable ground ---------------------------------------------------------------------------------
    def stage(self, ref: str, slot: str, name: str, data: bytes) -> dict:
        if slot not in SLOTS:
            raise GroundError("bad slot")
        if len(data) > self.settings.max_input_mb * 1024 * 1024:
            raise GroundError("input too large")
        rel = safe_name(name)
        base = self._live_root(ref) / "in" / slot
        path = base / rel
        try:
            _mkdirs(base, path.parent, 0o755)
        except (FileExistsError, NotADirectoryError) as exc:
            raise GroundError("a file already has the name of that folder") from exc
        if path.is_dir():
            raise GroundError("a folder has that name")
        # A new file is moved into place, never written over: a running job's snapshot keeps the old content.
        fd, tmp = tempfile.mkstemp(prefix="stage-", dir=self._live_root(ref))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.chmod(tmp, 0o444)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return {"sha256": _sha(data), "size": len(data)}

    def unstage(self, ref: str, slot: str, name: str) -> dict:
        """Delete one staged file (its group took it off the list). Missing is fine."""
        if slot not in SLOTS:
            raise GroundError("bad slot")
        path = self._live_root(ref) / "in" / slot / safe_name(name)
        found = path.is_file()
        path.unlink(missing_ok=True)
        return {"removed": found}

    def _snapshot(self, ref: str, run_id: str) -> Path:
        """Hard-link every staged file into runs/<run_id>/in: what the hash check reads is what the job sees."""
        root = self._live_root(ref)
        snap = root / "runs" / run_id
        shutil.rmtree(snap, ignore_errors=True)
        snap.mkdir(mode=0o700)
        for slot in SLOTS:
            base, dst = root / "in" / slot, snap / "in" / slot
            dst.mkdir(parents=True)
            dst.chmod(0o755)
            for p in sorted(base.rglob("*")):
                to = dst / p.relative_to(base)
                if p.is_symlink():
                    raise GroundError("unexpected link among the staged files")
                if p.is_dir():
                    to.mkdir()
                    to.chmod(0o755)
                else:
                    os.link(p, to)
        return snap

    def build_spec(self, ref: str, run_id: str, timeout_s: int) -> ContainerSpec:
        s, root = self.settings, self._live_root(ref)
        snap = root / "runs" / safe_part(run_id, "run id")
        root = snap if snap.is_dir() else root
        uid, _, gid = s.run_user.partition(":")
        own = f"uid={uid},gid={gid or uid},mode=0700"
        return ContainerSpec(
            name=f"agora-ng-{ref}-{run_id}"[:120], image=s.image_ref(), keeper=["sleep", str(timeout_s + 120)],
            user=s.run_user, cpus=s.cpus, memory_mb=s.memory_mb, pids_limit=s.pids_limit, nofile_limit=s.nofile_limit,
            tmpfs={"/work": f"rw,nosuid,nodev,size={s.work_tmpfs_mb}m,{own}",
                   "/tmp": f"rw,nosuid,nodev,noexec,size=16m,{own}",
                   "/out": f"rw,nosuid,nodev,noexec,size={s.out_tmpfs_mb}m,{own}"},
            mounts=[Mount(str(root / "in" / slot), f"/in/{slot}", read_only=True) for slot in SLOTS],
            env={"HOME": "/work", "TMPDIR": "/tmp", "PYTHONDONTWRITEBYTECODE": "1", "AGORA_OUT": "/out"},
            labels={LABEL: ref, "agora.ng.run": run_id})

    def staged_hashes(self, ref: str, base: Path | None = None) -> dict[str, list[str]]:
        """{slot: sorted sha256 of every staged file} (what the job will see at /in/a and /in/b)."""
        root = (base or self._live_root(ref)) / "in"
        out: dict[str, list[str]] = {}
        for slot in SLOTS:
            base = root / slot
            out[slot] = sorted(_sha(p.read_bytes()) for p in base.rglob("*") if p.is_file() and not p.is_symlink())
        return out

    def check_inputs(self, ref: str, allowed: dict[str, list[str]], exact: bool, base: Path | None = None) -> None:
        """Refuse to run unless the staged files are exactly (exact) or only (subset) the approved hashes."""
        staged = self.staged_hashes(ref, base)
        for slot in SLOTS:
            want = sorted(allowed.get(slot, []))
            have = staged.get(slot, [])
            if (exact and have != want) or (not exact and not set(have) <= set(want)):
                raise GroundError("staged inputs do not match the approved input hashes")

    def run(self, ref: str, run_id: str, command: list[str], timeout_s: int | None = None, *,
            inputs: dict[str, list[str]] | None = None, inputs_exact: bool = False,
            output_schema: dict | None = None) -> dict:
        """Run `command` in a fresh sealed container. Returns status, exit code, duration and the HELD outputs
        as [{name, sha256, size}] (never their bytes). With `inputs` ({slot: [sha256]}) the staged files are checked
        first; with `output_schema` ({files?, max_total_bytes?}) outputs outside it are deleted and the run is
        `output_rejected`."""
        if not command or not all(isinstance(c, str) and c for c in command):
            raise GroundError("command must be a non-empty list of strings")
        safe_part(run_id, "run id")
        if not self._slots.acquire(timeout=RUN_SLOT_WAIT_S):
            raise GroundError("too many jobs are running")
        try:
            snap = self._snapshot(ref, run_id)
            try:
                if inputs is not None:
                    self.check_inputs(ref, inputs, inputs_exact, snap)
                return self._run(ref, run_id, command, timeout_s, output_schema)
            finally:
                shutil.rmtree(snap, ignore_errors=True)
        finally:
            self._slots.release()

    def _run(self, ref: str, run_id: str, command: list[str], timeout_s: int | None,
             output_schema: dict | None) -> dict:
        timeout = max(1, min(timeout_s or self.settings.timeout_s, self.settings.max_timeout_s))
        spec = self.build_spec(ref, run_id, timeout)
        status, exit_code, outputs = "error", None, []
        t0 = time.monotonic()
        try:
            self.client.start(spec)  # inside the try: a start that times out may still leave a container behind
            res = self.client.exec(spec.name, command, timeout)
            exit_code = None if res.timed_out else res.exit_code
            if res.timed_out:
                status = "timeout"
            elif self._oom_killed(spec.name):
                status = "oom"
            else:
                status = "succeeded" if res.exit_code == 0 else "failed"
                outputs = self._collect(ref, run_id, spec.name)
        finally:
            self.client.remove(spec.name)  # kills a timed-out job, drops /work /tmp /out
        if outputs and output_schema and not _fits(outputs, output_schema):
            shutil.rmtree(self._root(ref) / "held" / run_id, ignore_errors=True)
            status, outputs = "output_rejected", []
        return {"status": status, "exit_code": exit_code, "duration_ms": int((time.monotonic() - t0) * 1000),
                "outputs": outputs, "image": spec.image, "container": spec.name,
                "limits": {"cpus": spec.cpus, "memory_mb": spec.memory_mb, "pids": spec.pids_limit,
                           "timeout_s": timeout, "network": "none"}}

    def sweep_stale(self, max_age_s: int) -> int:
        """Delete what a dead process or control plane left behind: one-shot grounds older than max_age_s, half-wiped
        ones, and session grounds past their own expiry (normally wiped by the control plane a day earlier)."""
        base, n = Path(self.settings.work_dir), 0
        if not base.is_dir():
            return 0
        now = time.time()
        for d in sorted(base.iterdir()):
            try:
                if d.is_symlink() or not d.is_dir():
                    continue
                ref = d.name.removesuffix(WIPING_SUFFIX)
                if self._is_stale(d, ref, now, max_age_s):
                    self.destroy(ref)
                    n += 1
            except (OSError, GroundError, DockerError) as exc:  # one stuck ground must not keep the others alive
                log.error("ground sweep failed (%s)", type(exc).__name__)
        return n

    @staticmethod
    def _is_stale(d: Path, ref: str, now: float, max_age_s: int) -> bool:
        if d.name.endswith(WIPING_SUFFIX):
            return True
        if ref.startswith(ONESHOT_PREFIX):
            return now - d.stat().st_mtime > max_age_s
        try:
            return now > int((d / EXPIRY_FILE).read_text())
        except (FileNotFoundError, ValueError):
            return False  # not ours, or from before grounds carried an expiry

    def _oom_killed(self, name: str) -> bool:
        res = self.client.exec(name, ["cat", "/sys/fs/cgroup/memory.events",
                                      "/sys/fs/cgroup/memory/memory.oom_control"], 15, 65_536)
        for line in res.stdout.decode(errors="replace").splitlines():
            k, _, v = line.partition(" ")
            if k == "oom_kill" and v.strip().isdigit() and int(v) > 0:
                return True
        return False

    def _collect(self, ref: str, run_id: str, name: str) -> list[dict]:
        cap = self.settings.out_tmpfs_mb * 1024 * 1024
        # tar headers and padding: 1.5 KB per entry is generous, and the entry count is bounded by the tmpfs inodes
        res = self.client.exec(name, ["tar", "-C", "/out", "-cf", "-", "."], 120, cap * 2 + 1024 * 1024)
        if res.timed_out or res.exit_code != 0:
            raise GroundError("could not read the output directory")
        held = self._live_root(ref) / "held" / run_id
        shutil.rmtree(held, ignore_errors=True)
        held.mkdir(mode=0o700)  # no parents: a ground wiped meanwhile must not come back
        try:
            return self._hold(res.stdout, held, cap)
        except BaseException:
            shutil.rmtree(held, ignore_errors=True)  # nothing of a refused output stays
            raise

    def _hold(self, tar: bytes, held: Path, cap: int) -> list[dict]:
        s = self.settings
        out, total = [], 0
        with tarfile.open(fileobj=io.BytesIO(tar), mode="r:") as tf:
            for m in tf:
                if m.isdir():
                    continue
                if not m.isreg():
                    continue  # symlinks, hard links, devices, fifos never leave
                rel = safe_name(m.name)
                total += m.size
                if len(out) >= s.max_output_files or total > cap:
                    raise GroundError("output limits exceeded")
                f = tf.extractfile(m)
                data = f.read() if f else b""
                dest = held / rel
                _mkdirs(held, dest.parent, 0o700)
                fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, stat.S_IRUSR | stat.S_IWUSR)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                out.append({"name": rel, "sha256": _sha(data), "size": len(data)})
        return out

    def read_output(self, ref: str, run_id: str, name: str) -> bytes:
        """Bytes of a held output. The control plane calls this only for a RELEASED export."""
        path = self._live_root(ref) / "held" / safe_part(run_id, "run id") / safe_name(name)
        if path.is_symlink() or not path.is_file():
            raise GroundError("output not found")
        return path.read_bytes()
