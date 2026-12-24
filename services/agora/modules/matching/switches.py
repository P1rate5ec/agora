"""Reading the matching switches (`AGORA_MATCHING_*`). The founder chose the defaults on 2026-12-23: README, "Defaults"."""
from __future__ import annotations

import os

ON = frozenset({"on", "1", "true", "yes"})
OFF = frozenset({"off", "0", "false", "no"})


def on(name: str, default: bool) -> bool:
    """The switch as set, or `default` when it is unset, empty or not a word we know."""
    value = os.environ.get(name, "").strip().lower()
    return value in ON or (default and value not in OFF)
