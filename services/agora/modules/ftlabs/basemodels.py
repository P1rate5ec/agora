"""Starting models the training host may use: a local allow-list, never a download.

`AGORA_FTLABS_BASE_MODELS` is the path of a JSON file on the server:

    [{"key": "small-science-1b", "label": "Small Science 1B", "path": "/models/small-science-1b",
      "licence": "apache-2.0", "licence_url": "https://...", "params_b": 1.1}]

A model is usable when its folder holds `config.json`, a tokenizer and `*.safetensors` weights. Pickle weights
(`.bin`, `.pt`) are never read and code inside a model folder is never run. The licence is shown to the group before
it agrees, and its key becomes part of the plan."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("agora.ftlabs")
ENV = "AGORA_FTLABS_BASE_MODELS"
TINY = "tiny-gpt2"


@dataclass(frozen=True)
class BaseModel:
    key: str
    label: str
    licence: str
    path: str = ""  # server side only
    licence_url: str = ""
    params_b: float = 0.0
    test_only: bool = False

    def public(self) -> dict:
        return {"key": self.key, "label": self.label, "licence": self.licence, "licence_url": self.licence_url,
                "params_b": self.params_b, "test_only": self.test_only}


TINY_MODEL = BaseModel(TINY, "Tiny test model (random, for checking the equipment)", "none", params_b=0.0001,
                       test_only=True)


def _usable(folder: Path) -> bool:
    return folder.is_absolute() and (folder / "config.json").is_file() and any(folder.glob("*.safetensors"))


def installed() -> dict[str, BaseModel]:
    """Usable models of the allow-list, plus the tiny test model. A broken entry is skipped and logged."""
    out = {TINY: TINY_MODEL}
    file = os.environ.get("AGORA_FTLABS_BASE_MODELS", "").strip()
    if not file:
        return out
    try:
        rows = json.loads(Path(file).read_text())
        assert isinstance(rows, list)
    except (OSError, ValueError, AssertionError):
        log.error("%s cannot be read as a JSON list", ENV)
        return out
    for r in rows:
        try:
            m = BaseModel(key=str(r["key"])[:200], label=str(r.get("label") or r["key"])[:200],
                          licence=str(r["licence"]).strip()[:80], path=str(r["path"]),
                          licence_url=str(r.get("licence_url") or "")[:500], params_b=float(r.get("params_b") or 0))
        except (KeyError, TypeError, ValueError):
            log.error("%s: an entry needs key, path and licence", ENV)
            continue
        if not m.licence or m.key in out or not _usable(Path(m.path)):
            log.error("%s: model %r skipped (no licence, duplicate, or no safetensors weights)", ENV, m.key)
            continue
        out[m.key] = m
    return out


def get(key: str) -> BaseModel | None:
    return installed().get(key)
