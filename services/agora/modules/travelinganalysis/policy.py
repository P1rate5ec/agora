"""Manifest validation and result enforcement (schema, size caps, small-cell suppression, no free text)."""
from __future__ import annotations

import json
import os
import re
from typing import Any

LANGUAGES = {"python", "r", "julia"}
TYPES = {"int", "float", "count", "category", "bool", "text"}
CAP_ROWS = 10_000
CAP_COLUMNS = 50
CAP_BYTES = 1_000_000
CATEGORY_MAX = 64
VALUES_MAX = 200
INT_MAX = 2**53
DIGITS = 6  # significant digits kept of every float: enough for a result, too few to hide data in
NUMERIC = ("int", "float", "bool")
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
ENTRY = re.compile(r"^[A-Za-z0-9_./-]{1,200}$")


def min_count_floor() -> int:
    return int(os.environ.get("AGORA_TA_MIN_COUNT_FLOOR", "5"))


def validate_manifest(m: dict) -> tuple[dict, list[str]]:
    """-> (normalised manifest, problems)."""
    p: list[str] = []
    lang = str(m.get("language", "")).lower()
    if lang not in LANGUAGES:
        p.append(f"language must be one of {sorted(LANGUAGES)}")
    entry = str(m.get("entrypoint", ""))
    if not ENTRY.fullmatch(entry) or ".." in entry or entry.startswith("/"):
        p.append("entrypoint must be a relative path inside the archive")
    schema = m.get("output_schema") or {}
    if not isinstance(schema, dict):
        return {}, [*p, "output_schema is required"]
    cols = schema.get("columns") or []
    allow_text = bool(m.get("allow_free_text", False))
    norm_cols = []
    if not isinstance(cols, list) or not cols:
        p.append("output_schema.columns is required")
        cols = []
    for c in cols[:CAP_COLUMNS + 1]:
        if not isinstance(c, dict):
            p.append("each column needs a name and a type")
            continue
        name, typ = str(c.get("name", "")), str(c.get("type", ""))
        if not NAME.fullmatch(name):
            p.append(f"bad column name {name[:64]!r}")
        if typ not in TYPES:
            p.append(f"column {name[:64]}: type must be one of {sorted(TYPES)}")
        if typ == "text" and not allow_text:
            p.append(f"column {name[:64]}: free-text columns need allow_free_text (and the owner's approval)")
        col: dict[str, Any] = {"name": name, "type": typ}
        values = c.get("values")
        if values:
            if typ != "category" or not isinstance(values, list) or len(values) > VALUES_MAX or not all(
                    isinstance(x, str) and _plain(x, CATEGORY_MAX) for x in values):
                p.append(f"column {name[:64]}: the allowed labels must be a short list of short texts")
            else:
                col["values"] = sorted(set(values))
        norm_cols.append(col)
    types = {c["type"] for c in norm_cols}
    if types & set(NUMERIC) and "count" not in types:
        p.append("add a count column (how many records are behind each row), so small groups can be hidden")
    if len({c["name"] for c in norm_cols}) != len(norm_cols):
        p.append("duplicate column names")
    try:
        max_rows = int(schema.get("max_rows", 100))
        max_cols = int(schema.get("max_columns", len(norm_cols)))
        max_bytes = int(schema.get("max_bytes", 65_536))
    except (TypeError, ValueError):
        p.append("max_rows/max_columns/max_bytes must be integers")
        max_rows, max_cols, max_bytes = 0, 0, 0
    if not 1 <= max_rows <= CAP_ROWS:
        p.append(f"max_rows must be 1..{CAP_ROWS}")
    if not 1 <= max_cols <= CAP_COLUMNS or len(norm_cols) > max_cols:
        p.append(f"max_columns must be 1..{CAP_COLUMNS} and cover the declared columns")
    if not 1 <= max_bytes <= CAP_BYTES:
        p.append(f"max_bytes must be 1..{CAP_BYTES}")
    out = {"language": lang, "entrypoint": entry, "allow_free_text": allow_text,
           "output_schema": {"columns": norm_cols, "max_rows": max_rows, "max_columns": max_cols,
                             "max_bytes": max_bytes}}
    return out, p


def canonical(columns: list[str], rows: list[list]) -> bytes:
    return json.dumps({"columns": columns, "rows": rows}, sort_keys=True, separators=(",", ":")).encode()


def _plain(v: str, limit: int, newlines: bool = False) -> bool:
    """Short, visible text: no control, zero-width or direction characters that could hide something."""
    return len(v) <= limit and all(ch.isprintable() or (newlines and ch == "\n") for ch in v)


def _check_cell(col: dict, v: Any) -> bool:
    typ = col["type"]
    if v is None:
        return True
    if typ in ("int", "count"):
        return isinstance(v, int) and not isinstance(v, bool) and abs(v) <= INT_MAX and (typ == "int" or v >= 0)
    if typ == "float":  # `<=` is False for NaN, and Infinity is above the limit
        return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) <= 1e300
    if typ == "bool":
        return isinstance(v, bool)
    if typ == "category":
        return isinstance(v, str) and _plain(v, CATEGORY_MAX) and ("values" not in col or v in col["values"])
    if typ == "text":
        return isinstance(v, str) and _plain(v, 2000, newlines=True)
    return False


def _violations(schema: dict, table: dict) -> list[str]:
    declared, cols, rows = schema["columns"], table.get("columns"), table.get("rows")
    v: list[str] = []
    if cols != [c["name"] for c in declared]:
        v.append("columns differ from the declared schema")
    if not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
        return [*v, "rows must be a list of lists"]
    if len(rows) > schema["max_rows"]:
        v.append(f"{len(rows)} rows exceed max_rows {schema['max_rows']}")
    if v:
        return v
    for i, r in enumerate(rows):
        if len(r) != len(declared):
            return [f"row {i}: wrong width"]
        bad = [c["name"] for c, cell in zip(declared, r, strict=True) if not _check_cell(c, cell)]
        if bad:
            return [f"row {i}: bad values in {bad[:5]}"]
    return []


def _small_rows(rows: list[list], count_idx: list[int], min_count: int) -> set[int]:
    """Rows that stand for too few records (or do not say how many). When such a row is hidden, a row that is the sum
    of all the others would give its number away again, so that one is hidden too."""
    small = {i for i, r in enumerate(rows) if any(r[j] is None or r[j] < min_count for j in count_idx)}
    hiding = any(rows[i][j] != 0 for i in small for j in count_idx)  # an empty group (0) needs no hiding
    if hiding and len(rows) > 2:
        for j in count_idx:
            total = sum(r[j] or 0 for r in rows)
            small |= {i for i, r in enumerate(rows) if i not in small and r[j] and r[j] * 2 == total}
    return small


def enforce(manifest: dict, min_count: int, table: dict) -> tuple[list[str], list[list] | None, int, list[str]]:
    """Check a runner's table against the declared schema. -> (columns, rows or None, suppressed, violations).
    Any violation blocks the whole result (rows None): no partial release of a non-conforming table."""
    schema = manifest["output_schema"]
    declared = schema["columns"]
    names = [c["name"] for c in declared]
    violations = _violations(schema, table)
    if violations:
        return names, None, 0, violations
    rows: list[list] = table["rows"]
    count_idx = [j for j, c in enumerate(declared) if c["type"] == "count"]
    small = _small_rows(rows, count_idx, min_count) if count_idx else set()
    suppressed, out_rows = 0, []
    size = len(canonical(names, []))
    for i, r in enumerate(rows):
        r2 = [float(f"{cell:.{DIGITS}g}") if c["type"] == "float" and cell is not None else cell
              for c, cell in zip(declared, r, strict=True)]
        if i in small:  # everything measured in this row goes: one kept count could give the hidden one away
            for j, c in enumerate(declared):
                if c["type"] != "category" and r2[j] is not None and not (c["type"] == "count" and r2[j] == 0):
                    r2[j] = None
                    suppressed += 1
        out_rows.append(r2)
        size += len(json.dumps(r2, separators=(",", ":"))) + (i > 0)  # counted as we go: never the whole table at once
        if size > schema["max_bytes"]:
            return names, None, 0, [f"more than max_bytes {schema['max_bytes']}"]
    return names, out_rows, suppressed, []
