"""AGORA_FIELDVERDICT_* numbers, read on every call."""
from __future__ import annotations

import os


def cfg(name: str, default: int) -> int:
    try:
        return int(os.environ.get(f"AGORA_FIELDVERDICT_{name}", "") or default)
    except ValueError:
        return default
