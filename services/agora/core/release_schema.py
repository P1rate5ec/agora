"""What one entry of `release_manifest.json` may hold (docs/RELEASE.md, "The manifest"). Checked when it is read: a
misspelt key would otherwise be a safety fact nobody looks at.

Only facts the code cannot tell belong here; the rest is derived (`agora.ops.feature`):
- `channel`, `disposition`, `money`, `providers`, `requires`: see agora.core.release.
- `flag`: the module's own main switch (`AGORA_FLAG_...`): every route answers 404 until it is 1. A test checks that.
- `env`: {variable: what it is for}: settings the module cannot work without in production and that no start check
  covers (core.modulekeys and Settings.problems() are covered already). A text that starts with "random key" says that
  32 random bytes in base64 will do, so the server can make it (small-server/feature.sh keys).
- `env_not_off`: {variable: why}: switches that are on when unset and must not be set to 0 on this server.
- `late_side_effects`: {kind: "drop" | "keep"}: what happens to outbound work that waited while the module was off for
  longer than `release_resume.LATE`. "drop": it speaks, runs or buys something and is stale. "keep": it takes
  something away, repairs, or is owed (a wipe, a removal, a refund) and must still happen, however late."""
from __future__ import annotations

import re
from typing import Any

LATE_CHOICES = ("drop", "keep")
_TYPES: dict[str, type | tuple[type, ...]] = {
    "channel": str, "disposition": str, "money": bool, "providers": list, "requires": list, "flag": str, "env": dict,
    "env_not_off": dict,    "late_side_effects": dict}


def entry_problem(name: str, entry: Any, channels: tuple[str, ...]) -> str:
    """The first thing wrong with one module's entry, or ""."""
    if not isinstance(entry, dict) or entry.get("channel") not in channels:
        return f"module {name} has no valid channel"
    for key, value in entry.items():
        if key not in _TYPES:
            return f"module {name} has an unknown key {key!r}"
        if not isinstance(value, _TYPES[key]):
            return f"module {name}: {key} has the wrong type"
    if any(not isinstance(v, str) for key in ("providers", "requires") for v in entry.get(key, ())):
        return f"module {name}: providers and requires are lists of names"
    if "flag" in entry and not re.fullmatch(r"AGORA_FLAG_[A-Z0-9_]+", entry["flag"]):
        return f"module {name}: flag must be the name of an AGORA_FLAG_ variable"
    if any(not re.fullmatch(r"AGORA_[A-Z0-9_]+", k) or not isinstance(v, str)
           for key in ("env", "env_not_off") for k, v in entry.get(key, {}).items()):
        return f"module {name}: env maps AGORA_ variables to what they are for"
    if any(v not in LATE_CHOICES for v in entry.get("late_side_effects", {}).values()):
        return f"module {name}: late_side_effects values are {' or '.join(LATE_CHOICES)}"
    return ""
