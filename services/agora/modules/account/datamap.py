"""What Agora stores about a member, table by table: `modules/<module>/data/privacy.json`, one file per module.

    {"member": {"name", "holds", "seen_by", "kept", "on_delete"} | null,    plain words for the member (about_me)
     "retention": "...", "seen_by": "...",                                   defaults for the tables below
     "tables": {"<table>": {
        "people": {"<column>": {"on_delete": "erase" | "unlink" | "keep: why", "export": true | "no: why"}},
        "text":   {"<column>": "erase" | "erase with <people column>, ..." | "keep: why"},
        "other":  ["<column>", ...],                 enums, ids of things, hashes: no member id, nothing a member wrote
        "retention": "...", "seen_by": "..."}}}

`erase`: the row goes. `unlink`: the row stays, the id goes. "erase with X": the text goes when the member in column X
deletes their account (text by somebody else in the same row stays). tests/privacy/test_datamap.py compares every
table of the schema with these files AND with what an export and an erasure really do, with every module on and in
launch mode. A new table or column fails it until it is declared here."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from agora.core import release

MODULES = Path(__file__).resolve().parent.parent
FILE = "data/privacy.json"
WORDS = ("name", "holds", "seen_by", "kept", "on_delete")


@lru_cache
def load() -> dict[str, dict[str, Any]]:
    """{module: its privacy.json}, for every module that has one."""
    return {p.parent.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(MODULES.glob(f"*/{FILE}"))}


def tables() -> dict[str, dict[str, Any]]:
    """{table: its declaration}, with the module's defaults filled in."""
    out: dict[str, dict[str, Any]] = {}
    for module, spec in load().items():
        for table, d in spec.get("tables", {}).items():
            if table in out:
                raise ValueError(f"{table} is declared by {out[table]['module']} and {module}")
            out[table] = {"module": module, "retention": spec.get("retention", ""), "seen_by": spec.get("seen_by", ""),
                          "people": {}, "text": {}, "other": [], **d}
    return out


def about_me(principal: Any) -> list[dict[str, str]]:
    """What Agora keeps about the member asking, in plain words: one block for each feature they can use now."""
    out = []
    for module, spec in load().items():
        words = spec.get("member")
        if words and release.may_use(module, principal):
            out.append({"key": module, **{k: words[k] for k in WORDS}})
    first = {"account": 0, "profile": 1}
    return sorted(out, key=lambda b: (first.get(b["key"], 2), b["name"].lower()))
