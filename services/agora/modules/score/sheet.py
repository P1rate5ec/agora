"""Pure score-sheet rules: schema validation, bounded precision, size caps. Numbers only; no free text."""
from __future__ import annotations

import hashlib
import json
import math
import re

MAX_FIELDS = 12
MAX_DECIMALS = 3
MAX_BYTES = 1024
MAX_ABS = 1_000_000_000
MAX_STEPS = 1_000_000  # distinct values one number may take: a "score" must not be able to carry data
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def _number(v: object, default: float) -> float:
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, int | float) or not abs(v) <= MAX_ABS:
        raise ValueError("min and max must be ordinary numbers up to a billion")
    return float(v)


def validate_schema(schema: dict) -> dict:
    fields = schema.get("fields") if isinstance(schema, dict) else None
    if not isinstance(fields, list) or not 1 <= len(fields) <= MAX_FIELDS:
        raise ValueError(f"schema needs 1 to {MAX_FIELDS} fields")
    out, seen = [], set()
    for f in fields:
        if not isinstance(f, dict):
            raise ValueError("each field needs a name, a lowest and a highest value")  # noqa: TRY004
        name = str(f.get("name", ""))
        if not _NAME.fullmatch(name) or name in seen:
            raise ValueError("field names: lowercase identifiers, unique")
        seen.add(name)
        lo, hi = _number(f.get("min"), 0.0), _number(f.get("max"), 1.0)
        dec = f.get("decimals", 2)
        if lo >= hi:
            raise ValueError("min must be below max")
        if isinstance(dec, bool) or not isinstance(dec, int) or not 0 <= dec <= MAX_DECIMALS:
            raise ValueError(f"decimals must be 0..{MAX_DECIMALS}")
        if (hi - lo) * 10**dec > MAX_STEPS:
            raise ValueError(f"{name}: the range is too fine; use fewer decimals or a smaller range")
        out.append({"name": name, "min": lo, "max": hi, "decimals": dec})
    return {"fields": out}


def max_bits(schema: dict) -> int:
    """The most information one sheet can carry: what a dishonest scoring program could smuggle out at worst."""
    return math.ceil(sum(math.log2((f["max"] - f["min"]) * 10 ** f["decimals"] + 1) for f in schema["fields"]))


def validate_sheet(schema: dict, sheet: dict) -> dict:
    """Return the sheet rounded to the agreed precision. Raises ValueError on any deviation."""
    fields = {f["name"]: f for f in schema["fields"]}
    if not isinstance(sheet, dict) or set(sheet) != set(fields):
        raise ValueError("sheet must have exactly the agreed fields")
    out = {}
    for name, f in fields.items():
        v = sheet[name]
        if isinstance(v, bool) or not isinstance(v, int | float) or not abs(v) <= 1e300:
            raise ValueError(f"{name}: numbers only")
        if not f["min"] <= v <= f["max"]:
            raise ValueError(f"{name}: out of range")
        out[name] = (round(float(v), f["decimals"]) if f["decimals"] else round(v)) + 0  # + 0: never "-0.0"
    if len(canonical(out)) > MAX_BYTES:
        raise ValueError("sheet too large")
    return out


def canonical(sheet: dict) -> bytes:
    return json.dumps(sheet, sort_keys=True, separators=(",", ":")).encode()


def sha256(sheet: dict) -> str:
    return hashlib.sha256(canonical(sheet)).hexdigest()
