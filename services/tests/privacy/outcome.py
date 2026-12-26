"""What an export and an erasure REALLY do to every table: fill them all (seed.py), export, erase, look.

`measure()` answers, for each table and each member column: is the row gone, is the id gone, was the row in the
export; and for each text column: whose departure removes it. test_datamap.py compares this with what is declared."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from agora.core.models import User
from agora.modules.account import erasure, service

from .seed import SUBJECT, Seeder

NAME, EMAIL = "Quenby Zephyrine Ott", "zq.subject@example.org"

OWN_RECORD = ("account_erasures",)


@dataclass
class TableOutcome:
    people: dict[str, str] = field(default_factory=dict)  # column -> erase | unlink | keep
    exported: dict[str, bool] = field(default_factory=dict)
    erased_text: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))  # text column -> member columns
    text: set[str] = field(default_factory=set)
    lost: bool = False  # a row that has nothing to do with the member went away
    orphans: set[str] = field(default_factory=set)  # tables whose deleted row this one still points at


@dataclass
class Measured:
    tables: dict[str, TableOutcome]
    export_errors: dict[str, str]
    failed_steps: list[str]


def _rows(db: Session, seeder: Seeder) -> dict[tuple[str, Any], dict[str, Any]]:
    out = {}
    for name, table in seeder.tables.items():
        if name == "users":
            continue
        keys = [c.name for c in table.primary_key.columns]
        for r in db.execute(table.select()).mappings():
            out[(name, r["id"] if "id" in r else tuple(r[k] for k in keys))] = dict(r)
    return out


def seed(db: Session, people_in_json: dict[str, Any] | None = None) -> Seeder:
    seeder = Seeder(people_in_json).build()
    for table in OWN_RECORD:  # the erasure writes these itself: one row per member
        seeder.values[table] = [v for v in seeder.values[table] if SUBJECT not in v.values()]
        seeder.rows = [r for r in seeder.rows if not (r.table == table and r.column)]
    db.add(User(id=SUBJECT, display_name=NAME, email=EMAIL, keycloak_sub="ks-zq", zulip_user_id="z-zq",
                mastodon_account_id="m-zq", age_checked=True, adult_confirmed=True))
    db.flush()
    refused = []
    for name, rows in seeder.values.items():
        for values in rows:
            try:
                with db.begin_nested():
                    db.execute(seeder.tables[name].insert(), values)
            except (SQLAlchemyError, ValueError) as exc:
                refused.append(f"{name}: {str(exc).splitlines()[0][:200]}")
    assert not refused, "seed.py could not fill:\n" + "\n".join(sorted(set(refused)))
    db.commit()
    return seeder


def measure(db: Session, people_in_json: dict[str, Any] | None = None) -> Measured:
    seeder = seed(db, people_in_json)
    export = service.collect_export(db, SUBJECT)
    db.rollback()
    dump = json.dumps(export, default=str, ensure_ascii=False)
    er = erasure.start(db, SUBJECT)
    db.commit()
    failed = [f"{s.step}: {s.error}" for s in erasure._steps(db, er.id) if s.status == "failed"]
    db.expire_all()
    after = _rows(db, seeder)
    out: dict[str, TableOutcome] = defaultdict(TableOutcome)
    for row in seeder.rows:
        now, seen = after.get((row.table, row.id)), out[row.table]
        if row.column:
            seen.people[row.column] = "erase" if now is None else "keep" if now[row.column] == SUBJECT else "unlink"
            seen.exported[row.column] = str(row.id) in dump or any(v in dump for v in row.texts.values())
            for col, value in row.texts.items():
                seen.text.add(col)
                if now is None or now.get(col) != value:
                    seen.erased_text[col].add(row.column)
        elif row.parent is None:
            seen.lost = seen.lost or now is None
            seen.text |= set(row.texts)
        elif now is not None and row.parent not in after:
            seen.orphans.add(row.parent[0])
    return Measured(dict(out), export["errors"], failed)
