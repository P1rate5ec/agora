"""Paths, links, snapshots, wiping and sweeping of the container provider (fake Docker client, real files)."""
import os
import subprocess
import time
from pathlib import Path

import pytest

from agora.modules.neutralground import container
from agora.modules.neutralground.config import NgSettings
from agora.modules.neutralground.container import ContainerGroundProvider, GroundError
from agora.modules.neutralground.docker_client import DockerCLIClient, DockerError, FakeDockerClient
from tests.neutralground.support import sha


@pytest.fixture
def p(tmp_path):
    return ContainerGroundProvider(FakeDockerClient(job=lambda s, a: (0, {"o": b"1"})), NgSettings(work_dir=str(tmp_path / "ng")))


@pytest.fixture
def ref(p):
    return p.provision("s", [], 1)["ref"]


@pytest.mark.parametrize("bad", ["..", ".", "", "a/b", "x\n", "../ng"])
def test_refs_and_run_ids_cannot_leave_the_work_dir(p, ref, bad):
    keep = Path(p.settings.work_dir).parent / "keep"
    keep.write_text("mine")
    for call in (lambda: p.destroy(bad), lambda: p.stage(bad, "a", "f", b"1"), lambda: p.run(ref, bad, ["true"]),
                 lambda: p.read_output(ref, bad, "o")):
        with pytest.raises(GroundError):
            call()
    assert keep.exists() and (Path(p.settings.work_dir) / ref).is_dir()


def test_a_running_job_keeps_the_files_it_was_approved_with(p, ref):
    p.stage(ref, "a", "d/x.csv", b"approved")
    seen = []

    def job(spec, argv):
        p.stage(ref, "a", "d/x.csv", b"swapped!")
        p.stage(ref, "b", "new.csv", b"late")
        for m in spec.mounts:
            seen.extend((m.target, f.read_bytes()) for f in Path(m.host_path).rglob("*") if f.is_file())
        return 0, {}

    p.client.job = job
    assert p.run(ref, "r1", ["true"], inputs={"a": [sha(b"approved")]}, inputs_exact=True)["status"] == "succeeded"
    assert seen == [("/in/a", b"approved")]
    assert not (Path(p.settings.work_dir) / ref / "runs" / "r1").exists()


def test_links_among_staged_files_stop_the_run(p, ref):
    os.symlink("/etc/passwd", Path(p.settings.work_dir) / ref / "in" / "a" / "x")
    with pytest.raises(GroundError):
        p.run(ref, "r1", ["true"])
    assert p.client.started == []


def test_file_and_folder_with_one_name(p, ref):
    p.stage(ref, "a", "d", b"1")
    with pytest.raises(GroundError):
        p.stage(ref, "a", "d/x", b"1")
    p.stage(ref, "a", "e/x", b"1")
    with pytest.raises(GroundError):
        p.stage(ref, "a", "e", b"1")
    assert p.unstage(ref, "a", "e/x") == {"removed": True} and p.unstage(ref, "a", "e/x") == {"removed": False}


def test_nothing_comes_back_after_a_wipe_during_a_run(p, ref):
    def job(spec, argv):
        p.destroy(ref)
        p.client.running[spec.name] = spec  # the daemon was slow to notice
        return 0, {"deep/er/o": b"1"}

    p.client.job = job
    with pytest.raises(GroundError):
        p.run(ref, "r1", ["true"])
    assert list(Path(p.settings.work_dir).iterdir()) == [] and not p.client.running


def test_a_failed_start_still_removes_the_container(p, ref):
    real = p.client.start

    def late(spec):
        real(spec)
        raise subprocess.TimeoutExpired("docker", 120)  # the daemon started it, but answered too late

    p.client.start = late
    with pytest.raises(subprocess.TimeoutExpired):
        p.run(ref, "r1", ["true"])
    assert not p.client.running


def test_refused_outputs_leave_nothing_held(p, ref):
    p.client.job = lambda s, a: (0, {"ok": b"1", "bad name": b"2"})
    with pytest.raises(GroundError):
        p.run(ref, "r1", ["true"])
    assert list((Path(p.settings.work_dir) / ref / "held").iterdir()) == []


def test_destroy_does_not_vouch_for_a_silent_daemon_and_can_be_repeated(p, ref):
    p.stage(ref, "a", "x", b"1")
    works = p.client.remove_labeled

    def down(label):
        raise DockerError("daemon does not answer")

    p.client.remove_labeled = down
    with pytest.raises(DockerError):
        p.destroy(ref)
    with pytest.raises(GroundError):
        p.stage(ref, "a", "x", b"1")  # already out of use
    p.client.remove_labeled = works
    ev = p.destroy(ref)
    assert ev["destroyed"] and ev["evidence"]["files_deleted"] == 1
    assert p.destroy(ref)["destroyed"]


def test_sweep_ends_forgotten_rooms_at_their_own_expiry(p, ref):
    other = p.provision("s2", [], 30)["ref"]
    base = Path(p.settings.work_dir)
    assert p.sweep_stale(60) == 0
    (base / ref / container.EXPIRY_FILE).write_text(str(int(time.time()) - 1))
    third = p.provision("s3", [], 30)["ref"]
    (base / third).rename(base / (third + container.WIPING_SUFFIX))  # a wipe that stopped half way
    assert p.sweep_stale(60) == 2
    assert [d.name for d in base.iterdir()] == [other]


def test_parallel_runs_are_limited(p, ref, monkeypatch):
    monkeypatch.setattr(container, "RUN_SLOT_WAIT_S", 0.01)
    refused = []

    def job(spec, argv):
        n = int(spec.name.rsplit("r", 1)[1])
        try:
            p.run(ref, f"r{n + 1}", ["true"])
        except GroundError as exc:
            refused.append(str(exc))
        return 0, {}

    p.client.job = job
    p.run(ref, "r1", ["true"])
    assert len(p.client.started) == container.MAX_PARALLEL_RUNS and refused == ["too many jobs are running"]


def test_cli_client_throws_away_or_caps_what_a_job_prints(tmp_path):
    fake = tmp_path / "docker"
    fake.write_text("#!/bin/sh\nhead -c 300000 /dev/zero\nexit 0\n")
    fake.chmod(0o755)
    c = DockerCLIClient(str(fake))
    assert c.exec("x", ["job"], 10).stdout == b""
    assert len(c.exec("x", ["tar"], 10, 400_000).stdout) == 300_000
    with pytest.raises(DockerError):
        c.exec("x", ["tar"], 10, 1000)
    fake.write_text("#!/bin/sh\nexec sleep 30\n")
    assert c.exec("x", ["tar"], 0.2, 1000).timed_out


def test_remote_worker_unstages_and_keeps_sweeping(p):
    from agora.modules.neutralground import jobspec
    from agora.modules.neutralground.executor_worker import ExecutionWorker, sweep_forever
    from agora.modules.neutralground.remote import RemoteGroundProvider

    priv, pub = jobspec.generate_keypair()
    worker = ExecutionWorker(p, pub, "img")
    remote = RemoteGroundProvider(worker.handle, priv, "img")
    ref = remote.provision("s", [], 1)["ref"]
    remote.stage(ref, "a", "x", b"1")
    assert remote.unstage(ref, "a", "x") == {"removed": True}
    (Path(p.settings.work_dir) / ref / container.EXPIRY_FILE).write_text("1")
    waits = []
    sweep_forever(worker, 60, waits.append, rounds=2)
    assert len(waits) == 2 and list(Path(p.settings.work_dir).iterdir()) == []
