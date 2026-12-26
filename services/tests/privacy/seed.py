"""Fill EVERY table of the schema with rows that concern one member, without knowing any module.

For each table: one "base" row (everyone in it is somebody else) and, per member column, one row in which only that
column is the member ("subject"). Rows point at each other through their `*_id` columns (`links`), and every row the
subject has a part in also gets one child row per table that refers to it, written by somebody else. Every text column
holds a marker that names its table and column, so after an erasure one look at the database tells what was left where.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Table, UniqueConstraint

from agora.core.db import Base
from agora.core.ids import utcnow

SUBJECT = "subject-000000000000000000000001"
MARK = "zq"  # every marker starts with it

# Columns that hold a member's id, by name. `test_datamap.py` fails on a string column whose name looks like a
# person but is neither here nor declared in the data map.
PERSON_RE = re.compile(
    r"(?:^|_)(?:user|owner|author|creator|asker|giver|receiver|requester|adviser|buyer|seller|arbiter|mediator|voter|expert"
    r"|builder|viewer|candidate|member|poster|helper|proposer|reporter|reviewer|recipient|lender|borrower|leaver|finisher"
    r"|editor|maker|tester|rater|ratee|other|sender|searcher|beneficiary|contact|submitter|signer|responder|teacher|learner"
    r"|blocker|blocked|muter|muted|restricter|restricted|approver|inviter|counterparty|reader|newcomer|lead|actor|payer"
    r"|company|party_a|party_b|lab_user|issued_to|by_user)(?:_id)?$"
    r"|_by$|^user_[ab]$")
NOT_PERSON = {"replaced_by_id", "opened_by_group", "checked_by_group", "chosen_by", "comparison_by", "removed_by",
              "locked_by", "user_agent"}
# Named like a person, but a worker, a group, a device or the engine's own id.
NOT_PERSON_IN = {"bots_bots.zulip_bot_user_id", "ftlabs_jobs.lease_owner", "score_proposals.asked_by",
                 "securemsg_devices.approved_by"}
TEXT_RE = re.compile(
    r"(?:^|_)(?:text|body|note|notes|title|name|names|description|summary|abstract|reason|statement|message|bio|why|comment"
    r"|comments|question|answer|query|pitch|teaser|agreement|terms|protocol|report|response|claim|prediction|mind|topic"
    r"|observations|premise|subject|label|url|email|skills|strengths|weaknesses|content|draft|asked|wrong|mattered|purpose"
    r"|plan_note|goal|specs|program|requirements|blockers|availability|tagline|about|website|location|phrase|institution"
    r"|problem|memo|link|sender|handle|scope|rules|definition|basis|conditions|expected|observed|quantity|system|method"
    r"|other|offered|funder|scheme|compensation|bridge|ref|criteria|environment|office|licensee|company|ident|token"
    r"|ciphertext|enc|sealed|key|secret|address|orcid|alias|doi)$")

# Columns the code looks up in a fixed list: a marker there would break the module instead of testing it.
FIXED = {"grantshelf_docs.part": "full_text", "grantshelf_loans.part": "full_text", "humanhand_entries.category": "conception",
         "ipregistry_records.license": "MIT", "rulebooks_rulebooks.template": "equal", "reputation_items.kind": "post"}
# Relations and one-per-parent rules that the column names or the schema do not say.
PARENTS = {("lookthenpay_purchases", "deal_id"): "escrow_deals"}
UNIQUE = {"agents_rooms": ("group_id",)}


@dataclass
class Row:
    table: str
    id: Any
    column: str | None  # the member column that holds the subject (None: a base or child row)
    parent: tuple[str, Any] | None = None  # the subject's row this child refers to
    texts: dict[str, str] = field(default_factory=dict)


def is_person(table: str, col: Any) -> bool:
    kind = type(col.type).__name__
    if kind != "String" or (col.type.length or 0) != 64 or col.name in NOT_PERSON or col.name == "id" \
            or f"{table}.{col.name}" in NOT_PERSON_IN or (table.endswith("_outbox") and col.name == "claimed_by"):
        return False
    return bool(PERSON_RE.search(col.name))


def _parents(tables: dict[str, Table]) -> dict[tuple[str, str], str]:
    """(table, column) -> the table that `*_id` column refers to, by name within the same module."""
    by_module: dict[str, dict[str, str]] = defaultdict(dict)
    for name in tables:
        module, _, rest = name.partition("_")
        for alias in {rest, rest.rstrip("s"), re.sub(r"ies$", "y", rest), re.sub(r"es$", "", rest),
                      rest.rsplit("_", 1)[-1].rstrip("s"), re.sub(r"ies$", "y", rest.rsplit("_", 1)[-1])}:
            by_module[module].setdefault(alias, name)
    out: dict[tuple[str, str], str] = {}
    for name, t in tables.items():
        module = name.partition("_")[0]
        for c in t.columns:
            if c.foreign_keys:
                out[(name, c.name)] = next(iter(c.foreign_keys)).column.table.name
            elif c.name == "group_id" or c.name.endswith("group_id"):
                out[(name, c.name)] = "groups"
            elif c.name.endswith("_id") and not is_person(name, c):
                parent = by_module[module].get(c.name[:-3])
                if parent and parent != name:
                    out[(name, c.name)] = parent
    return {**out, **PARENTS}


class Seeder:
    def __init__(self, json_people: dict[str, dict[str, Any]] | None = None) -> None:
        import agora.main  # noqa: F401

        self.tables: dict[str, Table] = dict(Base.metadata.tables)
        self.parents = _parents(self.tables)
        self.rows: list[Row] = []
        self.values: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.n = 0
        self.json_people = json_people or {}
        self.others: set[str] = set()
        self.used: dict[tuple[str, tuple[str, ...]], set[tuple]] = defaultdict(set)

    def other(self) -> str:
        self.n += 1
        who = f"other-{self.n:026d}"
        self.others.add(who)
        return who

    def _value(self, table: str, c: Any, row: Row) -> Any:
        kind = type(c.type).__name__
        if f"{table}.{c.name}" in FIXED:
            return FIXED[f"{table}.{c.name}"]
        if is_person(table, c):
            return SUBJECT if c.name == row.column else self.other()
        if c.foreign_keys or (table, c.name) in self.parents:
            parent = self.parents[(table, c.name)]
            return row.parent[1] if row.parent and row.parent[0] == parent else f"{parent}-base"[:64]
        if kind.startswith("Embedding"):
            return [1.0] + [0.0] * 255
        default = c.default.arg if c.default is not None and c.default.is_scalar else None
        if kind in ("String", "Text", "CareerStage") or hasattr(c.type, "length") and kind not in ("LargeBinary",):
            size = c.type.length or 200
            if default not in (None, "") and size <= 64:
                return default
            if TEXT_RE.search(c.name) or default is None or size > 64:
                self.n += 1
                value = f"{MARK}{self.n}.{table}.{c.name}"[:size]
                row.texts[c.name] = value
                return value
            return default
        if kind == "DateTime":
            return utcnow() + timedelta(days=30) if re.search("expire|until|due|close|ends", c.name) else (
                None if c.nullable else utcnow())
        if kind == "Boolean":
            return default if default is not None else False
        if kind in ("Integer", "BigInteger", "Float", "Double", "Numeric"):
            if c.primary_key:
                self.n += 1
                return self.n
            return default if default is not None else 1
        if kind == "LargeBinary":
            self.n += 1
            return f"{MARK}{self.n}.{table}.{c.name}".encode()
        if kind == "Date":
            return datetime.now().date()
        spec = self.json_people.get(f"{table}.{c.name}")
        if spec is not None:
            return spec
        if c.default is not None and callable(c.default.arg):
            return c.default.arg(None)
        return default if default is not None else ({} if c.nullable is False else None)

    def _make_unique(self, t: Table, values: dict[str, Any]) -> None:
        """Rows that would break a unique rule get their own parent (a second version of the same thing would not be
        allowed in the app either)."""
        keys = {tuple(sorted(c.name for c in u.columns)) for u in t.constraints if isinstance(u, UniqueConstraint)}
        keys |= {tuple(sorted(c.name for c in i.columns)) for i in t.indexes if i.unique}
        keys |= {(c.name,) for c in t.columns if c.unique}
        if t.name in UNIQUE:
            keys.add(UNIQUE[t.name])
        for key in sorted(keys):
            if tuple(values[k] for k in key) in self.used[(t.name, key)]:
                self.n += 1
                col = next((k for k in key if (t.name, k) in self.parents), None)
                if col is not None:
                    values[col] = self.add(self.parents[(t.name, col)], f"own-{self.n}", None).id
                else:
                    col = next((k for k in key if isinstance(values[k], int)), None) or next(
                        k for k in key if values[k] != SUBJECT)
                    values[col] = self.n if isinstance(values[col], int) else f"{MARK}{self.n}"
        for key in keys:
            self.used[(t.name, key)].add(tuple(values[k] for k in key))

    def add(self, table: str, ident: str, column: str | None, parent: tuple[str, Any] | None = None) -> Row:
        t = self.tables[table]
        row = Row(table, ident, column, parent)
        values: dict[str, Any] = {}
        for c in t.columns:
            values[c.name] = ident[:64] if c.name == "id" and type(c.type).__name__ == "String" else self._value(table, c, row)
        self._make_unique(t, values)
        if "id" in values:
            row.id = values["id"]
        else:
            pk = list(t.primary_key.columns)
            row.id = tuple(values[p.name] for p in pk)
        self.values[table].append(values)
        self.rows.append(row)
        return row

    def build(self) -> Seeder:
        children: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for (child, col), parent in self.parents.items():
            children[parent].append((child, col))
        mine: list[Row] = []
        for name in sorted(self.tables):
            if name == "users":
                continue
            self.add(name, f"{name}-base", None)
            for c in self.tables[name].columns:
                if is_person(name, c):
                    mine.append(self.add(name, f"{name}-{c.name}", c.name))
        for row in mine:
            for child in sorted({c for c, _ in children.get(row.table, [])}):
                self.n += 1
                self.add(child, f"{child}-child-{self.n}", None, (row.table, row.id))
        return self
