"""The promises a seller can make about a file: which kinds exist, what each needs, how each reads in plain words.

One list (`CLAIMS`) drives the validation of a listing, the wording on screens and the claim builder on the web and
the phone (`GET /lookthenpay/claims`). Every kind here is answered by `check_job.py`; nothing else is accepted.
"""
from __future__ import annotations

import json
import re
from typing import Any

from agora.core.errors import BadRequest

MAX_CLAIMS = 20
MAX_NAME = 200
MAX_LIST = 50
MAX_SPEC_BYTES = 16_000  # the claims travel to the sealed room as one command argument
MAX_COUNT = 10**12
FORMATS = {"csv": "CSV table", "tsv": "TSV table", "json": "JSON", "jsonl": "JSON Lines", "parquet": "Parquet",
           "zip": "ZIP archive", "gzip": "GZIP file", "pdf": "PDF", "png": "PNG picture", "jpeg": "JPEG picture",
           "hdf5": "HDF5 file", "sqlite": "SQLite database"}
TYPES = {"number": "a number", "integer": "a whole number", "date": "a date (YYYY-MM-DD)"}
AID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")

CLAIMS: list[dict[str, Any]] = [
    {"kind": "row_count_at_least", "label": "Has at least this many rows", "params": ["min"]},
    {"kind": "row_count_at_most", "label": "Has at most this many rows", "params": ["max"]},
    {"kind": "columns_include", "label": "Contains these columns", "params": ["columns"]},
    {"kind": "rows_complete", "label": "Every row has every column", "params": []},
    {"kind": "no_missing_values", "label": "No missing values", "params": ["columns?"]},
    {"kind": "column_range", "label": "A column's numbers stay in a range", "params": ["column", "min?", "max?"]},
    {"kind": "column_type", "label": "A column holds one type of value", "params": ["column", "type"]},
    {"kind": "allowed_values", "label": "A column holds only these values", "params": ["column", "values"]},
    {"kind": "unique_values", "label": "No repeats in a column", "params": ["column"]},
    {"kind": "no_formulas", "label": "No spreadsheet formulas in the cells", "params": []},
    {"kind": "format_is", "label": "Is this type of file", "params": ["format"]},
    {"kind": "sha256_equals", "label": "Is exactly the file with this checksum", "params": ["sha256"]},
    {"kind": "metric_at_least", "label": "A reported result is at least this high", "params": ["metric", "min"]},
    {"kind": "metric_at_most", "label": "A reported result is at most this high", "params": ["metric", "max"]},
]
KINDS = tuple(c["kind"] for c in CLAIMS)
_PARAMS = {c["kind"]: c["params"] for c in CLAIMS}


def catalogue() -> dict:
    return {"claims": CLAIMS, "formats": [{"value": k, "label": v} for k, v in FORMATS.items()],
            "types": [{"value": k, "label": v} for k, v in TYPES.items()], "max_claims": MAX_CLAIMS}


def _name(v: Any, what: str) -> str:
    if not isinstance(v, str) or not v.strip() or len(v.strip()) > MAX_NAME:
        raise BadRequest(f"{what} must be 1 to {MAX_NAME} characters")
    return v.strip()


def _names(v: Any, what: str) -> list[str]:
    if not isinstance(v, list) or not v or len(v) > MAX_LIST:
        raise BadRequest(f"{what} must be a list of 1 to {MAX_LIST} entries")
    return list(dict.fromkeys(_name(x, what) for x in v))


def _count(v: Any, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= MAX_COUNT:
        raise BadRequest(f"{what} must be a whole number")
    return v


def _number(v: Any, what: str) -> float | int:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not -1e30 < v < 1e30:
        raise BadRequest(f"{what} must be a number")
    return v


def _value(kind: str, key: str, v: Any) -> Any:
    if key == "columns":
        return _names(v, "columns")
    if key == "values":
        return _names(v, "values")
    if key in ("column", "metric"):
        return _name(v, key)
    if key == "format":
        if v not in FORMATS:
            raise BadRequest("file type must be one of: " + ", ".join(FORMATS))
        return v
    if key == "type":
        if v not in TYPES:
            raise BadRequest("value type must be one of: " + ", ".join(TYPES))
        return v
    if key == "sha256":
        s = str(v).strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", s):
            raise BadRequest("the checksum must be a SHA-256 (64 characters, 0-9 and a-f)")
        return s
    if kind.startswith("row_count"):
        return _count(v, "the number of rows")
    return _number(v, key)


def _params(kind: str, raw: Any) -> dict:
    raw = raw or {}
    if not isinstance(raw, dict):
        raise BadRequest("claim settings must be an object")
    spec = {p.rstrip("?"): p.endswith("?") for p in _PARAMS[kind]}
    unknown = set(raw) - set(spec)
    if unknown:
        raise BadRequest(f"unknown setting for {kind}: {min(str(u) for u in unknown)[:40]}")
    out = {}
    for key, optional in spec.items():
        v = raw.get(key)
        if v in (None, "", []):
            if not optional:
                raise BadRequest(f"the claim {kind} needs {key}")
            continue
        out[key] = _value(kind, key, v)
    if kind == "column_range":
        if "min" not in out and "max" not in out:
            raise BadRequest("a range needs a lowest value, a highest value, or both")
        if out.get("min", float("-inf")) > out.get("max", float("inf")):
            raise BadRequest("the lowest value is above the highest value")
    return out


def normalize(raw: list[dict]) -> list[dict]:
    """Validated claims [{id, kind, params}]; 400 with a sentence a person can act on."""
    if not raw:
        raise BadRequest("at least one machine-checkable claim is required")
    if len(raw) > MAX_CLAIMS:
        raise BadRequest(f"a listing can make at most {MAX_CLAIMS} claims")
    seen: set[str] = set()
    out = []
    for i, a in enumerate(raw):
        aid = str(a.get("id") or f"a{i + 1}")
        kind = a.get("kind")
        if kind not in KINDS:
            raise BadRequest("claim kind must be one of: " + ", ".join(KINDS))
        if not AID.match(aid) or aid in seen:
            raise BadRequest("every claim needs its own short id (letters, digits, - and _)")
        seen.add(aid)
        out.append({"id": aid, "kind": kind, "params": _params(kind, a.get("params"))})
    if len(json.dumps(out)) > MAX_SPEC_BYTES:
        raise BadRequest("the claims are too long; use fewer or shorter names")
    return out


def _quoted(names: list[str]) -> str:
    shown = ", ".join(f"“{n}”" for n in names[:8])
    return shown + (f" and {len(names) - 8} more" if len(names) > 8 else "")


def _n(v: float) -> str:
    """The number exactly as it will be compared (never 1.2e+06 for 1234567)."""
    return f"{int(v):,}" if float(v).is_integer() and abs(v) < 1e15 else repr(v)


def describe(a: dict) -> str:
    """One plain sentence per claim (also for listings made before a kind had settings of its own)."""
    p, k = a.get("params") or {}, a.get("kind")
    try:
        if k == "row_count_at_least":
            return f"Has at least {int(p['min']):,} rows"
        if k == "row_count_at_most":
            return f"Has at most {int(p['max']):,} rows"
        if k == "columns_include":
            return f"Contains the columns {_quoted(p['columns'])}"
        if k == "no_missing_values":
            return f"No missing values in {_quoted(p['columns'])}" if p.get("columns") else "No missing values anywhere"
        if k == "column_range":
            lo, hi = p.get("min"), p.get("max")
            span = (f"between {_n(lo)} and {_n(hi)}" if lo is not None and hi is not None
                    else f"{_n(lo)} or higher" if lo is not None else f"{_n(hi)} or lower")
            return f"Every value in “{p['column']}” is {span}"
        if k == "column_type":
            return f"Every value in “{p['column']}” is {TYPES[p['type']]}"
        if k == "allowed_values":
            return f"“{p['column']}” holds only {_quoted(p['values'])}"
        if k == "unique_values":
            return f"No repeated values in “{p['column']}”"
        if k == "format_is":
            read = p["format"] in ("csv", "tsv", "json", "jsonl")
            return f"The file is a {FORMATS[p['format']]}" + ("" if read else ", judged by its first bytes only")
        if k == "sha256_equals":
            return f"The file's checksum is {p['sha256'][:12]}…"
        if k in ("metric_at_least", "metric_at_most"):
            low = k == "metric_at_least"
            return f"The result “{p['metric']}” in the file is at {'least' if low else 'most'} {_n(p['min' if low else 'max'])}"
    except (KeyError, TypeError, ValueError):
        pass
    return next((c["label"] for c in CLAIMS if c["kind"] == k), "A machine-checked claim")


def with_text(rows: list[dict]) -> list[dict]:
    return [{**a, "text": describe(a)} for a in rows or []]
