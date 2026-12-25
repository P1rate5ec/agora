"""TrainingBackend interface, job spec validation and compute estimate. Real training lives in `training_torch.py`
(optional `.[training]` extra); the default backend is a practice one that never trains and says so."""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from .storage import ArtifactStore, LocalArtifactStore, PracticeStore, model_key, safetensors_ok

METHODS = ("lora", "qlora", "full")
GPU_PRESETS = {"a100-80g": 312e12, "h100-80g": 989e12, "l40s": 362e12}  # dense bf16 peak FLOP/s
MAX_HOURS = 24 * 7


def _number(spec: dict, key: str, default: float) -> float:
    try:
        v = float(spec.get(key, default))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key} must be a number") from exc
    if not math.isfinite(v):
        raise ValueError(f"{key} must be a number")
    return v


def validate_spec(spec: dict) -> dict:
    """Job spec: {method, base_model, params_b, train_tokens_m, epochs, learning_rate, lora_rank?, lora_alpha?,
    batch_size, max_seq_len, gpu, gpus, max_steps, seed, max_hours}. Raises ValueError."""
    method = spec.get("method")
    if method not in METHODS:
        raise ValueError(f"method must be one of {', '.join(METHODS)}")
    whole = lambda key, default: int(_number(spec, key, default))
    out: dict[str, Any] = {
        "method": method, "base_model": str(spec.get("base_model") or "").strip()[:200],
        "params_b": _number(spec, "params_b", 0), "train_tokens_m": _number(spec, "train_tokens_m", 0),
        "epochs": whole("epochs", 1), "learning_rate": _number(spec, "learning_rate", 2e-4),
        "batch_size": whole("batch_size", 8), "max_seq_len": whole("max_seq_len", 4096),
        "gpu": str(spec.get("gpu", "a100-80g")), "gpus": whole("gpus", 1),
        "max_steps": whole("max_steps", 100), "seed": whole("seed", 0), "max_hours": whole("max_hours", 24),
    }
    if method in ("lora", "qlora"):
        out["lora_rank"] = whole("lora_rank", 16)
        out["lora_alpha"] = whole("lora_alpha", 32)
        if not 1 <= out["lora_rank"] <= 512 or not 1 <= out["lora_alpha"] <= 1024:
            raise ValueError("lora_rank 1 to 512, lora_alpha 1 to 1024")
    if not out["base_model"]:
        raise ValueError("choose a starting model")
    if not 0 < out["params_b"] <= 10_000:
        raise ValueError("model size must be above 0 and at most 10000 billion")
    if not 0 < out["train_tokens_m"] <= 10_000_000:
        raise ValueError("amount of text must be above 0 million tokens")
    if not 1 <= out["epochs"] <= 20 or not 0 < out["learning_rate"] < 1 or not 1 <= out["gpus"] <= 512:
        raise ValueError("passes 1 to 20, learning rate between 0 and 1, graphics cards 1 to 512")
    if not 1 <= out["max_steps"] <= 1_000_000 or not 1 <= out["batch_size"] <= 4096 or not 1 <= out["max_seq_len"] <= 1_048_576:
        raise ValueError("steps 1 to 1000000, batch size 1 to 4096, example length 1 to 1048576")
    if not 1 <= out["max_hours"] <= MAX_HOURS or not 0 <= out["seed"] < 2**31:
        raise ValueError(f"time limit 1 to {MAX_HOURS} hours, seed 0 or more")
    if out["gpu"] not in GPU_PRESETS:
        raise ValueError(f"gpu must be one of {', '.join(sorted(GPU_PRESETS))}")
    return out


def estimate(spec: dict, utilisation: float = 0.35) -> dict:
    """Rough compute: full fine-tune ~6*N*T FLOPs; LoRA/QLoRA ~4*N*T (no weight gradients for frozen base).
    Order-of-magnitude only."""
    n = spec["params_b"] * 1e9
    t = spec["train_tokens_m"] * 1e6 * spec["epochs"]
    flops = (6 if spec["method"] == "full" else 4) * n * t
    gpu_hours = flops / (GPU_PRESETS[spec["gpu"]] * utilisation) / 3600
    return {"flops": flops, "gpu_hours": round(gpu_hours, 2), "wall_hours": round(gpu_hours / spec["gpus"], 2),
            "assumed_utilisation": utilisation}


# ---- backends ----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Run:
    """What a backend gets: one attempt of one job, with the registered data of one engagement only."""
    job_id: str
    engagement_id: str
    attempt: int
    spec: dict
    sources: tuple[dict, ...] = ()  # ({source_id, sha256}, ...)
    started_at: datetime | None = None


@dataclass
class Progress:
    state: str  # running | succeeded | failed | cancelled
    percent: int = 0
    code: str = ""  # failures.TEXT key when failed
    metrics: dict = field(default_factory=dict)
    weights_file: str = ""


class TrainingBackend(Protocol):
    name: str
    practice: bool  # True: nothing useful is trained; every screen and record says so
    max_running: int
    store: ArtifactStore

    def problem(self, spec: dict) -> str: ...  # a failures.TEXT key when this backend can never run `spec`, else ""
    def start(self, run: Run) -> str: ...  # returns a reference; must not block for the length of the training
    def poll(self, ref: str, run: Run, now: datetime) -> Progress: ...
    def cancel(self, ref: str) -> None: ...


@dataclass
class FakeTrainingBackend:
    """Practice runs for development and test servers. Keeps no state: progress follows the clock, results follow the
    job id, so the API and the worker agree and a restart loses nothing."""

    seconds: float = 90.0
    name: str = "fake"
    practice: bool = True
    max_running: int = 5
    store: ArtifactStore = field(default_factory=PracticeStore)

    def problem(self, spec: dict) -> str:
        return ""

    def start(self, run: Run) -> str:
        return f"practice:{run.job_id}"

    def cancel(self, ref: str) -> None:
        return None

    def poll(self, ref: str, run: Run, now: datetime) -> Progress:
        elapsed = (now - run.started_at).total_seconds() if run.started_at else 0.0
        if elapsed < self.seconds:
            return Progress("running", percent=max(1, min(99, int(100 * elapsed / self.seconds))))
        r = hashlib.sha256(run.job_id.encode()).digest()
        before, drop = 2.0 + r[0] / 255, 0.25 + r[1] / 512
        after = round(before * (1 - drop), 4)
        return Progress("succeeded", percent=100, weights_file=PracticeStore.NAMES[0], metrics={
            "practice": True, "steps": run.spec.get("max_steps", 0), "eval_loss_before": round(before, 4),
            "eval_loss_after": after, "improved": True, "seconds": int(self.seconds)})


# Numbers a member may see. Anything else a backend reports (paths, device names, host details) is dropped.
PUBLIC_METRICS = ("practice", "test_only", "steps", "train_loss_first", "train_loss_last", "eval_loss_before",
                  "eval_loss_after", "eval_perplexity_after", "improved", "trainable_params", "total_params", "seconds",
                  "examples", "held_out_examples")


def public_metrics(metrics: dict) -> dict:
    return {k: metrics[k] for k in PUBLIC_METRICS if isinstance(metrics.get(k), int | float | bool)}


def collect_files(store: ArtifactStore, engagement_id: str, job_id: str) -> dict[str, dict]:
    """{file name: {size, sha256}} of what is really in the store for this job, measured now."""
    prefix = model_key(engagement_id, job_id)
    out = {}
    for key in store.list(prefix):
        name = key.rsplit("/", 1)[-1]
        out[name] = {"size": store.size(key), "sha256": store.sha256(key)}
    return out


def weights_readable(store: ArtifactStore, engagement_id: str, job_id: str, files: dict[str, dict]) -> bool:
    """Every safetensors file is whole: a sane header whose parts lie inside the file and cover it (no truncated or
    padded file, nothing hidden after the weights). Only the header is read."""
    names = [n for n in files if n.endswith(".safetensors")]
    return bool(names) and all(
        safetensors_ok(store.chunks(model_key(engagement_id, job_id, n)), files[n]["size"]) for n in names)


def backend_from_settings() -> TrainingBackend:
    """AGORA_FTLABS_BACKEND: fake (default) | torch (TorchTrainingBackend, needs the `.[training]` extra)."""
    from agora.core.config import get_settings

    s = get_settings()
    name = s.ftlabs_backend.strip().lower()
    if name == "fake":
        return FakeTrainingBackend()
    if name == "torch":
        if not (s.ftlabs_artifact_dir and s.ftlabs_dataset_dir):
            raise LookupError("AGORA_FTLABS_BACKEND=torch needs AGORA_FTLABS_ARTIFACT_DIR and AGORA_FTLABS_DATASET_DIR")
        from .datasets import DatasetStore
        from .training_torch import TorchTrainingBackend

        return TorchTrainingBackend(LocalArtifactStore(s.ftlabs_artifact_dir), DatasetStore(s.ftlabs_dataset_dir))
    raise LookupError(f"unknown AGORA_FTLABS_BACKEND {name!r} (fake | torch)")


_backend: list[TrainingBackend | None] = [None]


def get_backend() -> TrainingBackend:
    if _backend[0] is None:
        _backend[0] = backend_from_settings()
    return _backend[0]


def set_backend(b: TrainingBackend | None) -> None:
    """Tests: force a backend; None returns to selection from settings on next use."""
    _backend[0] = b
