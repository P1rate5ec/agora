"""Real TrainingBackend: PyTorch + PEFT (LoRA) or full fine-tuning on the local machine (CPU or CUDA).

`start` launches `python -m agora.modules.ftlabs.training_runner <run folder>` and returns at once, so a long training
never holds a web request, a database transaction or the worker. The run folder is the only link between the two:

    job.json     written here: the spec, the registered data files (path + SHA-256), the starting model, the output folder
    status.json  written by the runner: state, percent, a heartbeat time, a failure code, the numbers
    cancel       written here to ask the runner to stop

The runner gets a short environment without Agora's secrets and with every model hub switched to offline.
Needs the optional extra `pip install -e '.[training]'` (torch, transformers, peft) on the training host.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import basemodels
from .datasets import DatasetStore
from .storage import LocalArtifactStore, model_key
from .training import Progress, Run

log = logging.getLogger("agora.ftlabs")
STALE_SECONDS = 15 * 60  # no heartbeat for this long: the run is lost
KEEP_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "CUDA_VISIBLE_DEVICES",
            "CUDA_HOME", "OMP_NUM_THREADS", "PYTHONPATH", "VIRTUAL_ENV", "SYSTEMROOT")
OFFLINE = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
           "TOKENIZERS_PARALLELISM": "false", "PYTHONUNBUFFERED": "1"}
Launcher = Callable[[Path], None]


def write_json(path: Path, data: dict) -> None:
    """Atomic: a reader sees the old file or the new one, never half of it."""
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def runner_env() -> dict[str, str]:
    return {**{k: os.environ[k] for k in KEEP_ENV if k in os.environ}, **OFFLINE}


_children: list[subprocess.Popen] = []


def launch_process(folder: Path) -> None:
    root = str(Path(__file__).resolve().parents[3])  # the folder that holds the `agora` package
    env = runner_env()
    env["PYTHONPATH"] = os.pathsep.join(p for p in (root, env.get("PYTHONPATH", "")) if p)
    _children[:] = [c for c in _children if c.poll() is None]  # reap finished runners
    with (folder / "log.txt").open("ab") as out:
        _children.append(subprocess.Popen([sys.executable, "-m", "agora.modules.ftlabs.training_runner", str(folder)],
                                          stdin=subprocess.DEVNULL, stdout=out, stderr=out, env=env, cwd=str(folder),
                                          start_new_session=True))


@dataclass
class TorchTrainingBackend:
    store: LocalArtifactStore
    data: DatasetStore
    launcher: Launcher = launch_process
    name: str = "torch"
    practice: bool = False
    max_running: int = field(default_factory=lambda: max(1, int(os.environ.get("AGORA_FTLABS_MAX_RUNNING", "") or 1)))

    def problem(self, spec: dict) -> str:
        if spec["method"] == "qlora":
            return "method_unsupported"  # needs bitsandbytes and a graphics card
        return "" if basemodels.get(spec["base_model"]) else "base_model_missing"

    def _folder(self, ref: str) -> Path:
        return self.store._path(f"runs/{ref}")

    def start(self, run: Run) -> str:
        ref = f"{run.job_id}-{run.attempt}"
        folder = self._folder(ref)
        for other in self.store.root.glob(f"runs/{run.job_id}-*"):  # an earlier attempt that may still be alive
            if other.name != ref:
                self.cancel(other.name)
        if self._launched(folder):
            return ref  # the worker stopped after launching and before saving: follow that run, never start a second
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        base = basemodels.get(run.spec["base_model"])
        if base is None:
            write_json(folder / "status.json", {"state": "failed", "code": "base_model_missing", "beat": time.time()})
            return ref
        self.store.delete_tree(model_key(run.engagement_id, run.job_id))  # leftovers of an earlier attempt
        files = [{"path": str(self.data.path(run.engagement_id, s["source_id"])), "sha256": s["sha256"]}
                 for s in run.sources]
        write_json(folder / "job.json", {"spec": run.spec, "files": files, "base_path": base.path,
                                         "store_root": str(self.store.root),
                                         "output": model_key(run.engagement_id, run.job_id)})
        write_json(folder / "status.json", {"state": "running", "percent": 0, "beat": time.time()})
        self.launcher(folder)
        return ref

    @staticmethod
    def _launched(folder: Path) -> bool:
        try:
            s = json.loads((folder / "status.json").read_text())
            return s.get("state") != "running" or time.time() - float(s.get("beat") or 0) <= STALE_SECONDS
        except (OSError, ValueError, TypeError, AttributeError):
            return False

    def poll(self, ref: str, run: Run, now: datetime) -> Progress:
        folder = self._folder(ref)
        try:
            s = json.loads((folder / "status.json").read_text())
        except (OSError, ValueError):
            return Progress("failed", code="lost")
        state = s.get("state")
        if state == "running":
            if time.time() - float(s.get("beat") or 0) > STALE_SECONDS:
                self.cancel(ref)  # should it still be alive, it stops at its next step
                return Progress("failed", code="lost")
            return Progress("running", percent=max(0, min(99, int(s.get("percent") or 0))))
        if state == "succeeded":
            return Progress("succeeded", percent=100, metrics=dict(s.get("metrics") or {}),
                            weights_file=str(s.get("weights_file") or ""))
        if state == "cancelled":
            return Progress("cancelled")
        return Progress("failed", code=str(s.get("code") or "unknown"))

    def cancel(self, ref: str) -> None:
        with contextlib.suppress(OSError):
            (self._folder(ref) / "cancel").touch()

    def forget(self, job_id: str) -> None:
        """Remove the run folders (settings, log, status) of a job; a runner that still works on it stops first."""
        for folder in self.store.root.glob(f"runs/{job_id}-*"):
            self.cancel(folder.name)
            state = folder / "status.json"
            with contextlib.suppress(OSError, ValueError):
                if json.loads(state.read_text()).get("state") == "running":
                    continue  # the runner still needs it; the folder holds no data, only settings
            self.store.delete_tree(f"runs/{folder.name}")
