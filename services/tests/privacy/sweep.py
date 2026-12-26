"""Search every table of the database for a member's traces (ids, name, e-mail, text)."""
from __future__ import annotations

import json
from collections.abc import Iterable
from typing import NamedTuple

from sqlalchemy.orm import Session

from agora.core.db import Base


class Trace(NamedTuple):
    table: str
    column: str
    row_id: str
    needle: str
    value: str


def _text(value: object) -> str:
    if value is None or isinstance(value, bool | int | float):
        return ""
    if isinstance(value, bytes | bytearray | memoryview):
        return bytes(value).decode("utf-8", "replace")
    if isinstance(value, str):
        return value
    return json.dumps(value, default=str, ensure_ascii=False)


def traces(db: Session, needles: Iterable[str], skip: Iterable[str] = ()) -> list[Trace]:
    """Every (table, column, row) that still contains one of `needles`, in any column of any table."""
    wanted, ignored, out = [n for n in needles if n], set(skip), []
    db.flush()
    for name, table in sorted(Base.metadata.tables.items()):
        if name in ignored:
            continue
        for row in db.execute(table.select()).mappings():
            for col, value in row.items():
                text = _text(value)
                for n in wanted:
                    if n in text:
                        out.append(Trace(name, col, str(row.get("id", "")), n, text[:200]))
    return out
