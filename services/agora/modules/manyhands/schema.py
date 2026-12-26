"""The data format each lab returns: `{"fields": {name: spec}, "max_rows": n}`.

`order` lists the names as the proposer wrote them (Postgres JSONB does not keep the order of object keys).

A spec is `{type, required, help}` plus `min`/`max` (number, integer), `max_length` (string) or `values` (enum).
"""
from __future__ import annotations

import json
import math
from typing import Any

TYPES = ("number", "integer", "string", "boolean", "enum")
MAX_FIELDS, MAX_ROWS, MAX_STRING, MAX_CHOICES, MAX_NAME = 100, 10_000, 2_000, 50, 64
MAX_NUMBER = 1e15  # beyond this, sums and means stop being exact (and huge integers overflow)
MAX_BYTES = 2_000_000  # one lab's rows, serialized
MAX_ERRORS = 100
MAX_COUNTED = 50  # distinct text answers listed in pooled counts
_KEYS = {"number": {"min", "max"}, "integer": {"min", "max"}, "string": {"max_length"}, "boolean": set(), "enum": {"values"}}
Err = dict[str, Any]  # {"row": 1-based row or None, "field": name or None, "message": str}


def _is_number(v: Any) -> bool:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return False
    return (isinstance(v, int) or math.isfinite(v)) and abs(v) <= MAX_NUMBER


def _check_spec(name: str, spec: Any) -> list[str]:
    if not isinstance(spec, dict) or spec.get("type") not in TYPES:
        return [f"field '{name}': type must be one of {', '.join(TYPES)}"]
    errs: list[str] = []
    t = spec["type"]
    unknown = set(spec) - {"type", "required", "help"} - _KEYS[t]
    if unknown:
        errs.append(f"field '{name}': {', '.join(sorted(map(str, unknown)))} does not apply to a {t} field")
    if not isinstance(spec.get("required", True), bool):
        errs.append(f"field '{name}': required must be true or false")
    if not isinstance(spec.get("help", ""), str) or len(spec.get("help", "")) > 300:
        errs.append(f"field '{name}': help must be text of at most 300 characters")
    for key in ("min", "max"):
        if key in spec and t in ("number", "integer") and not _is_number(spec[key]):
            errs.append(f"field '{name}': {key} must be a number")
    if not errs and "min" in spec and "max" in spec and spec["min"] > spec["max"]:
        errs.append(f"field '{name}': min is above max")
    n = spec.get("max_length", MAX_STRING)
    if t == "string" and not (isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= MAX_STRING):
        errs.append(f"field '{name}': max length must be 1 to {MAX_STRING}")
    if t == "enum":
        values = spec.get("values")
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_CHOICES:
            errs.append(f"field '{name}': list 1 to {MAX_CHOICES} choices")
        elif not all(isinstance(v, str) and v == v.strip() and 0 < len(v) <= 200 for v in values):
            errs.append(f"field '{name}': each choice is 1 to 200 characters, without spaces at the ends")
        elif len(set(values)) != len(values):
            errs.append(f"field '{name}': two choices are the same")
    return errs


def check_schema(schema: Any) -> list[str]:
    fields = schema.get("fields") if isinstance(schema, dict) else None
    if not isinstance(fields, dict) or not fields:
        return ["add at least one field for the data each lab returns"]
    if len(fields) > MAX_FIELDS:
        return [f"too many fields (max {MAX_FIELDS})"]
    errs: list[str] = []
    order = schema.get("order", [])
    if set(schema) - {"fields", "max_rows", "order"} or not (isinstance(order, list) and all(isinstance(n, str) for n in order)):
        errs.append("the data format has only fields, max_rows and the order of the fields")
    max_rows = schema.get("max_rows", MAX_ROWS)
    if not isinstance(max_rows, int) or isinstance(max_rows, bool) or not 1 <= max_rows <= MAX_ROWS:
        errs.append(f"the row limit must be 1 to {MAX_ROWS}")
    seen: set[str] = set()
    for name, spec in fields.items():
        if not name or name != name.strip() or len(name) > MAX_NAME or not name.isprintable() or name == "__proto__":
            errs.append(f"field name '{name[:MAX_NAME]}': 1 to {MAX_NAME} characters, without spaces at the ends")
            continue
        if name.casefold() in seen:
            errs.append(f"two fields are called '{name}'")
        seen.add(name.casefold())
        errs += _check_spec(name, spec)
    return errs


def field_names(schema: dict) -> list[str]:
    """The field names in the proposer's order."""
    fields = schema.get("fields") or {}
    order = [n for n in schema.get("order") or [] if n in fields]
    return list(dict.fromkeys([*order, *fields]))


def ordered(schema: dict) -> dict:
    """The data format with its field order written down, ready to store."""
    return {**schema, "order": field_names(schema)}


def _check_value(spec: dict, v: Any) -> str | None:
    t = spec["type"]
    if t in ("number", "integer"):
        if isinstance(v, bool) or not isinstance(v, int | float):
            return f"expected a {'whole number' if t == 'integer' else 'number'}"
        if not _is_number(v):
            return "not a usable number (too large, or not finite)"
        if t == "integer" and isinstance(v, float) and not v.is_integer():
            return "expected a whole number"
        if "min" in spec and v < spec["min"]:
            return f"below the minimum of {spec['min']}"
        if "max" in spec and v > spec["max"]:
            return f"above the maximum of {spec['max']}"
    elif t == "string":
        limit = spec.get("max_length", MAX_STRING)
        if not isinstance(v, str):
            return "expected text"
        if len(v) > limit:
            return f"longer than {limit} characters"
    elif t == "boolean":
        if not isinstance(v, bool):
            return "expected yes or no"
    elif v not in spec.get("values", []):
        return "must be one of: " + ", ".join(spec.get("values", []))
    return None


def row_errors(schema: dict, rows: Any) -> list[Err]:
    """Every problem with a lab's rows (empty list = valid)."""
    def whole(message: str) -> list[Err]:
        return [{"row": None, "field": None, "message": message}]

    if not isinstance(rows, list) or not rows:
        return whole("add at least one row of data")
    max_rows = int(schema.get("max_rows", MAX_ROWS))
    if len(rows) > max_rows:
        return whole(f"too many rows (max {max_rows})")
    fields = schema["fields"]
    errs: list[Err] = []
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            errs.append({"row": i, "field": None, "message": "not a row of named values"})
            continue
        for extra in sorted(set(row) - set(fields)):
            errs.append({"row": i, "field": extra[:MAX_NAME], "message": "this field is not part of the study"})
        for name in field_names(schema):
            spec, v = fields[name], row.get(name)
            if v is None or v == "":
                if spec.get("required", True):
                    errs.append({"row": i, "field": name, "message": "missing"})
                elif v == "":
                    errs.append({"row": i, "field": name, "message": "leave empty values out"})
                continue
            message = _check_value(spec, v)
            if message:
                errs.append({"row": i, "field": name, "message": message})
        if len(errs) >= MAX_ERRORS:
            return errs[:MAX_ERRORS]
    if not errs and len(json.dumps(rows, ensure_ascii=False).encode()) > MAX_BYTES:
        return whole(f"the data is larger than {MAX_BYTES // 1_000_000} MB")
    return errs


def error_line(e: Err) -> str:
    where = f"row {e['row']}: " if e["row"] else ""
    return where + (f"{e['field']}: " if e["field"] else "") + e["message"]


def _mean(vals: list) -> float:
    return math.fsum(vals) / len(vals)


def _summary(spec: dict, per_lab: dict[str, list]) -> dict[str, Any]:
    vals = [v for lab_vals in per_lab.values() for v in lab_vals]
    if spec["type"] in ("number", "integer"):
        if not vals:
            return {"n": 0}
        mean = _mean(vals)
        sd = math.sqrt(math.fsum((v - mean) ** 2 for v in vals) / (len(vals) - 1)) if len(vals) > 1 else None
        return {"n": len(vals), "mean": mean, "sd": sd, "min": min(vals), "max": max(vals),
                "mean_of_lab_means": _mean([_mean(v) for v in per_lab.values() if v])}
    counts: dict[str, int] = {}
    for v in vals:
        key = ("yes" if v else "no") if isinstance(v, bool) else str(v)
        counts[key] = counts.get(key, 0) + 1
    out: dict[str, Any] = {"n": len(vals), "counts": counts}
    if len(counts) > MAX_COUNTED:
        top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_COUNTED]
        out["counts"], out["other_values"] = dict(top), len(vals) - sum(c for _, c in top)
    return out


def pool(schema: dict, per_lab: dict[str, list[dict]]) -> dict[str, Any]:
    """Pooled summary. Keys of `per_lab` must be distinct labels. Every row counts once (`mean`);
    `mean_of_lab_means` weighs every lab the same."""
    out: dict[str, Any] = {"labs": len(per_lab), "rows": sum(len(r) for r in per_lab.values()), "fields": {}, "per_lab": {}}
    for name, spec in schema["fields"].items():
        values = {lab: [r[name] for r in rows if r.get(name) is not None] for lab, rows in per_lab.items()}
        out["fields"][name] = {"type": spec["type"], **_summary(spec, values)}
    for lab, rows in per_lab.items():
        d: dict[str, Any] = {"rows": len(rows)}
        for name, spec in schema["fields"].items():
            vals = [r[name] for r in rows if r.get(name) is not None]
            if spec["type"] in ("number", "integer") and vals:
                d[f"{name}_mean"] = _mean(vals)
        out["per_lab"][lab] = d
    return out
