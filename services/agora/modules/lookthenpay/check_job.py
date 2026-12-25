"""Look Then Pay fixed check script, run INSIDE the sealed container. Standard library only.

`python -I -c <source> <assertions_json> <artifact_path> <out_dir>`: reads the file once, as a stream, and writes ONLY
`results.json` = {assertion_id: true|false}. No measured value, row, column name or sample leaves.

Rows are read from CSV or TSV (first line = column names), JSON Lines (one object per line) and JSON (a list of
objects, or an object with "rows" and/or "metrics"; at most MAX_JSON bytes, because JSON has to be read whole).
Nothing is unpacked, imported, evaluated or executed: a zip, gzip, Parquet, PDF or picture is recognised by its first
bytes only, so there is no archive to blow up. Whatever cannot be read, or goes over a limit below, makes the claims
that depend on it FAIL; it never makes one pass.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import sys
from typing import Any, BinaryIO

MAX_FIELD = 1_000_000  # characters in one cell
MAX_COLUMNS = 10_000
MAX_JSON = 32 * 1024 * 1024
MAX_LINE = 8 * 1024 * 1024  # characters in one row, also when quotes spread it over many lines
MAX_MEMORY = 480 * 1024 * 1024  # the room has 512 MB: running out must be an answer ("fails"), not a killed job
MAX_DISTINCT = 2_000_000  # rows a "no repeats" claim can cover (8 bytes per value are kept)
MAX_CPU_S = 240
MISSING = frozenset({"", "na", "n/a", "nan", "null", "none", "#n/a", "-"})
NUMBER = re.compile(r"^[+-]?(\d{1,40}(\.\d{0,40})?|\.\d{1,40})([eE][+-]?\d{1,3})?$")
DAY = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])([T ][0-9:.+Zz-]{4,32})?$")
MAGIC = ((b"PK\x03\x04", "zip"), (b"\x1f\x8b", "gzip"), (b"PAR1", "parquet"), (b"%PDF-", "pdf"),
         (b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"), (b"\x89HDF\r\n\x1a\n", "hdf5"),
         (b"SQLite format 3\x00", "sqlite"))
COLUMN_KINDS = ("no_missing_values", "column_range", "column_type", "unique_values", "allowed_values")


class Unreadable(ValueError):
    pass


def as_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    return str(v)


def as_number(s: str) -> float | None:
    s = s.strip()
    if not NUMBER.match(s):
        return None
    f = float(s)
    return f if math.isfinite(f) else None


def has_type(s: str, kind: str) -> bool:
    if kind == "text":
        return True
    if kind == "date":
        return bool(DAY.match(s.strip()))
    n = as_number(s)
    return n is not None and (kind == "number" or (kind == "integer" and n == int(n)))


class Tracker:
    """Watches one claim about cell values while the rows stream past. `ok` turns False once and stays False."""

    def __init__(self, a: dict, columns: list[str]) -> None:
        p = a.get("params", {})
        self.kind = a["kind"]
        names = p.get("columns") or ([p["column"]] if p.get("column") else [])
        self.index = [columns.index(c) for c in names if c in columns]
        # Two columns of the same name: nobody could say which one the claim is about, so it does not hold.
        self.ok = all(columns.count(c) == 1 for c in names) and (bool(names) or self.kind in ("no_missing_values", "no_formulas"))
        self.all = not names
        self.low = float(p["min"]) if p.get("min") is not None else -math.inf
        self.high = float(p["max"]) if p.get("max") is not None else math.inf
        self.type = p.get("type", "")
        self.allowed = {str(v) for v in p.get("values", [])}
        self.seen: set[bytes] = set()

    def row(self, cells: list[str]) -> None:
        if not self.ok:
            return
        for s in (cells if self.all else [cells[i] if i < len(cells) else "" for i in self.index]):
            if not self.cell(s):
                self.ok = False
                self.seen.clear()
                return

    def cell(self, s: str) -> bool:
        missing = s.strip().lower() in MISSING
        if self.kind == "no_missing_values":
            return not missing
        if self.kind == "no_formulas":
            return not (s[:1] in "=+-@\t\r" and s != "" and as_number(s) is None and not missing)
        if self.kind == "unique_values":  # empty cells count too: two empty ids are a repeat
            h = hashlib.blake2b(s.strip().encode("utf-8", "replace"), digest_size=8).digest()
            if h in self.seen or len(self.seen) >= MAX_DISTINCT:
                return False
            self.seen.add(h)
            return True
        if missing:
            return True  # empty cells are the business of `no_missing_values`
        if self.kind == "column_range":
            n = as_number(s)
            return n is not None and self.low <= n <= self.high
        if self.kind == "column_type":
            return has_type(s, self.type)
        return s.strip() in self.allowed  # allowed_values


class Rows:
    """Row count, column names, "every row has every column" and the value trackers."""

    def __init__(self, assertions: list[dict]) -> None:
        self.wanted = [a for a in assertions if a["kind"] in COLUMN_KINDS or a["kind"] == "no_formulas"]
        self.columns: list[str] = []
        self.rows = 0
        self.even = True
        self.trackers: dict[str, Tracker] = {}

    def header(self, columns: list[str]) -> None:
        if not columns or len(columns) > MAX_COLUMNS:
            raise Unreadable("no usable header")
        self.columns = columns
        self.trackers = {str(a["id"]): Tracker(a, columns) for a in self.wanted}
        for t in self.trackers.values():
            if t.kind == "no_formulas":  # a spreadsheet runs a formula in the first line too
                t.row(columns)

    def add(self, cells: list[str]) -> None:
        if len(cells) > MAX_COLUMNS:
            raise Unreadable("a row is too wide")
        self.rows += 1
        if len(cells) != len(self.columns):
            self.even = False
        for t in self.trackers.values():
            t.row(cells)

    def add_object(self, o: Any) -> None:
        if not isinstance(o, dict):
            raise Unreadable("a row is not an object")
        if not self.columns:
            self.header([str(k) for k in o])
        if set(o) != set(self.columns):
            self.even = False
        self.rows += 1
        cells = [as_text(o.get(c)) for c in self.columns]
        for t in self.trackers.values():
            t.row(cells)
            if len(o) > len(self.columns) and t.kind == "no_formulas":
                t.row([as_text(v) for v in o.values()])

    def facts(self) -> dict:
        return {"rows": self.rows, "columns": self.columns, "even": self.even,
                "cells": {k: t.ok for k, t in self.trackers.items()}}


def _refuse_constant(_: str) -> None:
    raise Unreadable("NaN or Infinity in JSON")


def _object(pairs: list[tuple[str, Any]]) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):  # readers disagree about which of the two counts
        raise Unreadable("a name appears twice in one object")
    return out


def _loads(raw: bytes) -> Any:
    return json.loads(raw.decode("utf-8-sig"), parse_constant=_refuse_constant, object_pairs_hook=_object)


class _Lines:
    """Lines for the CSV reader with a budget per row, so that a file that is one endless row is never held in memory."""

    def __init__(self, text: io.TextIOWrapper) -> None:
        self.text, self.used = text, 0

    def __iter__(self) -> _Lines:
        return self

    def __next__(self) -> str:
        line = self.text.readline(MAX_LINE + 1 - self.used)
        self.used += len(line)
        if self.used > MAX_LINE:
            raise Unreadable("a row is too long")
        if "\x00" in line:
            raise Unreadable("not text")
        if not line:
            raise StopIteration
        return line


def _delimited(f: BinaryIO, assertions: list[dict]) -> dict:
    text = io.TextIOWrapper(f, encoding="utf-8-sig", errors="strict", newline="")
    try:
        first = text.readline(MAX_LINE)
        tab = first.count("\t") > first.count(",")
        text.seek(0)
        csv.field_size_limit(MAX_FIELD)
        lines = _Lines(text)
        reader = csv.reader(lines, delimiter="\t" if tab else ",", strict=True)
        out = Rows(assertions)
        out.header([h.strip() for h in next(reader, [])])
        lines.used = 0
        for r in reader:
            lines.used = 0
            if r:
                out.add(r)
        return {"format": "tsv" if tab else "csv", **out.facts()}
    finally:
        text.detach()


def _json_lines(f: BinaryIO, assertions: list[dict]) -> dict:
    out = Rows(assertions)
    while line := f.readline(MAX_LINE + 1):
        if len(line) > MAX_LINE:
            raise Unreadable("line too long")
        if line.strip():
            out.add_object(_loads(line))
    if not out.columns:
        raise Unreadable("no rows")
    return {"format": "jsonl", **out.facts()}


def _json(f: BinaryIO, size: int, assertions: list[dict]) -> dict:
    if size > MAX_JSON:
        raise Unreadable("JSON file too large to check")
    obj = _loads(f.read())
    if not isinstance(obj, (list, dict)):
        raise Unreadable("not a table")
    facts: dict = {"format": "json"}
    rows = obj if isinstance(obj, list) else obj.get("rows", [])
    if isinstance(rows, list):
        out = Rows(assertions)
        try:
            for o in rows:
                out.add_object(o)
            facts.update(out.facts())
        except Unreadable:
            facts["rows"] = len(rows)
    if isinstance(obj, dict) and isinstance(obj.get("metrics"), dict):
        facts["metrics"] = obj["metrics"]
    return facts


READ_ERRORS = (ValueError, csv.Error, RecursionError, MemoryError, OverflowError, KeyError, TypeError)


def measure_file(f: BinaryIO, assertions: list[dict]) -> dict:
    """The facts the claims are compared with. An unreadable file yields its size, hash and nothing else."""
    h, size = hashlib.sha256(), 0
    while block := f.read(1 << 20):
        h.update(block)
        size += len(block)
    facts: dict = {"sha256": h.hexdigest(), "size": size}
    f.seek(0)
    head = f.read(4096)
    f.seek(0)
    known = next((name for magic, name in MAGIC if head.startswith(magic)), None)
    if known or not head:
        return {**facts, "format": known or "empty"}
    start = head.removeprefix(b"\xef\xbb\xbf").lstrip()[:1]
    readers: list[Any] = [lambda: _delimited(f, assertions)]
    if start == b"[":
        readers = [lambda: _json(f, size, assertions), *readers]
    elif start == b"{":
        readers = [lambda: _json(f, size, assertions), lambda: _json_lines(f, assertions), *readers]
    for read in readers:
        f.seek(0)
        try:
            return {**facts, **read()}
        except READ_ERRORS:
            continue
    return facts


def measure(data: bytes, assertions: list[dict] | None = None) -> dict:
    return measure_file(io.BytesIO(data), assertions or [])


def _one(a: dict, facts: dict) -> bool:
    kind, p = a["kind"], a.get("params", {})
    if kind == "row_count_at_least":
        return int(facts.get("rows", -1)) >= int(p["min"])
    if kind == "row_count_at_most":
        return 0 <= int(facts.get("rows", -1)) <= int(p["max"])
    if kind == "columns_include":
        return set(p["columns"]) <= set(facts.get("columns", []))
    if kind == "sha256_equals":
        return facts.get("sha256") == p["sha256"]
    if kind == "format_is":
        return facts.get("format") == p["format"]
    if kind in ("metric_at_least", "metric_at_most"):
        v = facts.get("metrics", {})[p["metric"]]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            return False
        return float(v) >= float(p["min"]) if kind == "metric_at_least" else float(v) <= float(p["max"])
    if kind == "rows_complete":
        return bool(facts.get("even")) and int(facts.get("rows", 0)) > 0
    if kind in COLUMN_KINDS or kind == "no_formulas":
        return int(facts.get("rows", 0)) > 0 and facts.get("cells", {}).get(str(a["id"])) is True
    return False


def evaluate(assertions: list[dict], facts: dict) -> dict[str, bool]:
    out: dict[str, bool] = {}
    for a in assertions:
        try:
            ok = _one(a, facts)
        except (KeyError, TypeError, ValueError, OverflowError):
            ok = False
        out[str(a["id"])] = bool(ok)
    return out


def _limits() -> None:
    try:
        import resource
    except ImportError:  # the container's own limits still apply
        return
    for what, soft, hard in ((resource.RLIMIT_CPU, MAX_CPU_S, MAX_CPU_S + 5), (resource.RLIMIT_AS, MAX_MEMORY, MAX_MEMORY)):
        try:
            resource.setrlimit(what, (soft, hard))
        except (ValueError, OSError):  # not on this system (macOS has no memory limit of this kind)
            continue


def main(argv: list[str]) -> int:
    assertions = json.loads(argv[0])
    with open(argv[1], "rb") as f:
        facts = measure_file(f, assertions)
    with open(os.path.join(argv[2], "results.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(evaluate(assertions, facts), sort_keys=True))
    return 0


if __name__ == "__main__":
    _limits()
    sys.exit(main(sys.argv[1:]))
