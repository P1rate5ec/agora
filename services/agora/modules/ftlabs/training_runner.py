"""One training run in its own process: `python -m agora.modules.ftlabs.training_runner <run folder>`.

See `training_torch.py` for the files in the run folder. Only local files are read, only safetensors weights are read
or written, and no code from a model folder is ever run.

Starting models: `tiny-gpt2` builds a 2-layer GPT-2 with RANDOM weights and a character-level tokenizer from the
training text (proof that the pipeline trains, measures and stores; useless as a language model). Every other model is
a local folder from the allow-list (`basemodels.py`).
"""
from __future__ import annotations

import json
import logging
import math
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .datasets import DataProblem, load_manifest
from .storage import LocalArtifactStore
from .training_torch import write_json

log = logging.getLogger("agora.ftlabs.runner")
BEAT_SECONDS = 20.0
MAX_POINTS = 100
TINY = {"n_layer": 2, "n_head": 2, "n_embd": 64, "n_positions": 128}


class Cancelled(Exception):
    pass


class CharTokenizer:
    """Character-level vocabulary built locally: ids 0..2 are pad, unk, eos."""

    def __init__(self, chars: list[str]):
        self.chars = chars
        self.index = {c: i + 3 for i, c in enumerate(chars)}

    @classmethod
    def build(cls, texts: list[str]) -> CharTokenizer:
        return cls(sorted({c for t in texts for c in t}))

    @property
    def vocab_size(self) -> int:
        return len(self.chars) + 3

    def encode(self, text: str) -> list[int]:
        return [self.index.get(c, 1) for c in text] + [2]

    def decode(self, ids: list[int]) -> str:
        return "".join(self.chars[i - 3] for i in ids if i >= 3 and i - 3 < len(self.chars))

    def save(self, folder: Path) -> None:
        (folder / "tokenizer.json").write_text(json.dumps({"type": "char", "chars": self.chars}))


class PretrainedTokenizer:
    """A local Hugging Face tokenizer behind the same three calls."""

    def __init__(self, path: str):
        from transformers import AutoTokenizer

        self.tok = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)

    def encode(self, text: str) -> list[int]:
        ids = self.tok(text, add_special_tokens=False)["input_ids"]
        return [*ids, self.tok.eos_token_id] if self.tok.eos_token_id is not None else list(ids)

    def save(self, folder: Path) -> None:
        self.tok.save_pretrained(str(folder))


def _batches(tok: Any, texts: list[str], seq: int, bs: int, torch: Any, shuffle_seed: int | None, device: str = "cpu"):
    """Pack all text into one stream, cut into windows of `seq`, yield padding-free batches."""
    ids = [i for t in texts for i in tok.encode(t)]
    wins = [ids[i:i + seq] for i in range(0, max(1, len(ids) - seq + 1), seq) if len(ids[i:i + seq]) > 1]
    if not wins:
        wins = [ids[:seq]]
    order = list(range(len(wins)))
    if shuffle_seed is not None:
        import random

        random.Random(shuffle_seed).shuffle(order)
    for i in range(0, len(order), bs):
        chunk = [wins[j] for j in order[i:i + bs]]
        n = min(len(c) for c in chunk)
        yield torch.tensor([c[:n] for c in chunk], dtype=torch.long, device=device)


def _eval_loss(model: Any, tok: Any, texts: list[str], seq: int, bs: int, torch: Any, device: str) -> float:
    model.eval()
    tot, n = 0.0, 0
    with torch.no_grad():
        for x in _batches(tok, texts, seq, bs, torch, None, device):
            out = model(input_ids=x, labels=x)
            tot += float(out.loss) * x.numel()
            n += x.numel()
    return tot / max(n, 1)


def _build_base(spec: dict, train: list[str], torch: Any, base_path: str) -> tuple[Any, Any]:
    if spec["base_model"] == "tiny-gpt2":
        from transformers import GPT2Config, GPT2LMHeadModel

        tok = CharTokenizer.build(train)
        torch.manual_seed(spec["seed"])
        return GPT2LMHeadModel(GPT2Config(vocab_size=tok.vocab_size, bos_token_id=2, eos_token_id=2, **TINY)), tok
    folder = Path(base_path)
    if not base_path or not (folder / "config.json").is_file() or not any(folder.glob("*.safetensors")):
        raise DataProblem("base_model_missing")
    from transformers import AutoModelForCausalLM

    torch.manual_seed(spec["seed"])
    model = AutoModelForCausalLM.from_pretrained(str(folder), local_files_only=True, trust_remote_code=False,
                                                 use_safetensors=True)
    return model, PretrainedTokenizer(str(folder))


def _add_lora(model: Any, spec: dict) -> Any:
    from peft import LoraConfig, get_peft_model

    tiny = spec["base_model"] == "tiny-gpt2"
    cfg = LoraConfig(r=spec["lora_rank"], lora_alpha=spec["lora_alpha"], lora_dropout=0.0, task_type="CAUSAL_LM",
                     target_modules=["c_attn", "c_proj"] if tiny else "all-linear", fan_in_fan_out=tiny)
    return get_peft_model(model, cfg)


def run_job(spec: dict, train: list[str], held_out: list[str], store: LocalArtifactStore, output: str, base_path: str = "",
            tick: Callable[[int], None] = lambda percent: None) -> dict[str, Any]:
    """Train, measure, store the files under `output/`. `tick(percent)` is called every step and may raise Cancelled."""
    import torch

    if spec["method"] == "qlora":
        raise DataProblem("method_unsupported")
    if not train:
        raise DataProblem("data_empty")
    t0 = time.time()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, tok = _build_base(spec, train, torch, base_path)
    limit = getattr(model.config, "max_position_embeddings", None) or getattr(model.config, "n_positions", 0) or 1024
    seq = max(2, min(spec["max_seq_len"], limit))
    if spec["method"] == "lora":
        model = _add_lora(model, spec)
    model.to(device)
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())
    bs = spec["batch_size"]
    eval_texts = held_out or train
    before = _eval_loss(model, tok, eval_texts, seq, bs, torch, device)
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=spec["learning_rate"])
    losses: list[float] = []
    step, max_steps = 0, spec["max_steps"]
    model.train()
    while step < max_steps:
        for x in _batches(tok, train, seq, bs, torch, spec["seed"] + step, device):
            loss = model(input_ids=x, labels=x).loss
            if not math.isfinite(loss.item()):
                raise DataProblem("bad_numbers")
            loss.backward()
            opt.step()
            opt.zero_grad()
            losses.append(round(loss.item(), 5))
            step += 1
            tick(int(95 * step / max_steps))
            if step >= max_steps:
                break
    after = _eval_loss(model, tok, eval_texts, seq, bs, torch, device)
    if not math.isfinite(after):
        raise DataProblem("bad_numbers")
    tick(96)  # last chance to stop before anything is stored
    every = max(1, len(losses) // MAX_POINTS)
    metrics = {"steps": step, "train_loss_first": losses[0], "train_loss_last": losses[-1], "train_losses": losses[::every],
               "eval_loss_before": round(before, 5), "eval_loss_after": round(after, 5),
               "eval_perplexity_after": round(math.exp(min(after, 700)), 4), "improved": after < before,
               "trainable_params": trainable, "total_params": total, "device": device, "examples": len(train),
               "held_out_examples": len(held_out), "seconds": round(time.time() - t0, 2),
               "test_only": spec["base_model"] == "tiny-gpt2"}
    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        model.save_pretrained(str(out_dir), safe_serialization=True)  # adapter_model.safetensors for LoRA
        _scrub_adapter_config(out_dir, spec["base_model"])
        tok.save(out_dir)
        (out_dir / "spec.json").write_text(json.dumps(spec, sort_keys=True))
        (out_dir / "metrics.json").write_text(json.dumps(metrics))
        for f in sorted(out_dir.iterdir()):
            if f.is_file():
                store.put_file(f"{output}/{f.name}", f)
    try:
        tick(97)
    except Cancelled:  # stopped while storing: keep nothing
        store.delete_tree(output)
        raise
    return {"metrics": metrics, "weights_file": _weights_file(store, output, spec["method"])}


def _weights_file(store: LocalArtifactStore, output: str, method: str) -> str:
    """The file whose SHA-256 names the model: the adapter, the single weights file, or the index of a split model
    (the index is rewritten to carry the SHA-256 of every part, so its own fingerprint covers all of them)."""
    if method == "lora":
        return "adapter_model.safetensors"
    names = [k.rsplit("/", 1)[-1] for k in store.list(output)]
    if "model.safetensors" in names:
        return "model.safetensors"
    index = "model.safetensors.index.json"
    data = json.loads(store.get(f"{output}/{index}"))
    data["part_sha256"] = {n: store.sha256(f"{output}/{n}") for n in names if n.endswith(".safetensors")}
    store.put(f"{output}/{index}", json.dumps(data, sort_keys=True).encode())
    return index


def _scrub_adapter_config(folder: Path, base_key: str) -> None:
    """The library writes the starting model's folder on this computer into the adapter files; write its name instead."""
    p = folder / "adapter_config.json"
    if p.is_file():
        cfg = json.loads(p.read_text())
        cfg["base_model_name_or_path"] = base_key
        p.write_text(json.dumps(cfg, indent=2, sort_keys=True))
    (folder / "README.md").unlink(missing_ok=True)  # an empty template that names the same folder
    c = folder / "config.json"
    if c.is_file():
        cfg = json.loads(c.read_text())
        cfg.pop("_name_or_path", None)
        c.write_text(json.dumps(cfg, indent=2, sort_keys=True))


def _failure_code(exc: BaseException) -> str:
    if isinstance(exc, DataProblem):
        return exc.code
    if isinstance(exc, ImportError):
        return "software_missing"
    if isinstance(exc, MemoryError) or "out of memory" in str(exc).lower():
        return "out_of_memory"
    return "unknown"


def main(folder: Path) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    status: dict[str, Any] = {"state": "running", "percent": 0}
    lock, stop = threading.Lock(), threading.Event()

    def save(**changes: Any) -> None:
        with lock:
            status.update(changes, beat=time.time())
            write_json(folder / "status.json", status)

    def beat() -> None:  # loading a large model takes minutes without a step; keep saying "alive"
        while not stop.wait(BEAT_SECONDS):
            save()

    def tick(percent: int) -> None:
        if (folder / "cancel").exists():
            raise Cancelled
        if percent != status["percent"]:
            save(percent=percent)

    threading.Thread(target=beat, daemon=True).start()
    try:
        job = json.loads((folder / "job.json").read_text())
        train, held = load_manifest(job["files"])
        tick(0)
        res = run_job(job["spec"], train, held, LocalArtifactStore(job["store_root"]), job["output"], job["base_path"], tick)
        end = {"state": "succeeded", "percent": 100, **res}
    except Cancelled:
        end = {"state": "cancelled"}
    except BaseException as exc:
        log.exception("training failed")
        end = {"state": "failed", "code": _failure_code(exc)}
    stop.set()
    save(**end)
    return 0 if end["state"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
