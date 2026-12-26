"""Every reportable thing, one by one: staff can read it, take it down, and a granted appeal puts it back."""
from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, LargeBinary
from sqlalchemy.types import TypeDecorator

from agora.core.crypto import seal_secret
from agora.core.db import Base
from agora.core.models import User
from agora.modules.moderation import content
from agora.modules.moderation.models import Removed, Report

WORDS = "words of a member"


def _fill(model, text: tuple[str, ...], owner: str):
    """A row with every required column set and WORDS in the reported ones."""
    values = {}
    for attr in model.__mapper__.column_attrs:
        col = attr.columns[0]
        kind = col.type.impl_instance if isinstance(col.type, TypeDecorator) else col.type
        shown = attr.key in text
        if col.primary_key or (not shown and (col.nullable or col.default is not None or col.server_default is not None)):
            continue
        if isinstance(kind, JSON):
            default = col.default.arg(None) if col.default is not None and callable(col.default.arg) else []
            values[attr.key] = {"note": WORDS} if isinstance(default, dict) else [WORDS]
        elif isinstance(kind, Boolean):
            values[attr.key] = False
        elif isinstance(kind, (Integer, Float)):
            values[attr.key] = 1
        elif isinstance(kind, DateTime):
            values[attr.key] = datetime.now(UTC)
        elif isinstance(kind, Date):
            values[attr.key] = date(2030, 1, 1)
        elif isinstance(kind, LargeBinary):
            values[attr.key] = b"x"
        elif attr.key.endswith("_enc"):
            values[attr.key] = seal_secret(WORDS)
        elif shown:
            values[attr.key] = WORDS[: getattr(kind, "length", None) or 99]
        else:
            values[attr.key] = owner[: getattr(kind, "length", None) or 99]
    return model(**values)


def _add(db, row, owner: str):
    """Store the row after the rows it belongs to: Postgres refuses a milestone without its deal."""
    for col in row.__table__.columns:
        for fk in col.foreign_keys:
            key, table = getattr(row, col.name), fk.column.table
            model = next(m.class_ for m in Base.registry.mappers if m.local_table is table)
            if key and db.get(model, key) is None:
                parent = _fill(model, (), owner)
                parent.id = key
                _add(db, parent, owner)
    db.add(row)
    db.flush()


def _snapshot(row) -> dict:
    return {a.key: getattr(row, a.key) for a in row.__mapper__.column_attrs if a.key != "updated_at"}


@pytest.mark.parametrize("ref", sorted(content.surfaces()))
def test_read_take_down_and_put_back(ref, db, make_user):
    s = content.surfaces()[ref]
    author = make_user()
    if s.model is User:
        row = author
    else:
        row = _fill(s.model, s.text, author.id)
        _add(db, row, author.id)
    kind = content.KIND
    rep = Report(target_kind=kind, target_id=f"{ref}:{getattr(row, s.by)}", reason="harassment", target_user_id=author.id)
    db.add(rep)
    db.flush()
    seen = content.view(db, rep)
    assert seen["state"] == "shown" and seen["label"] == s.label
    before = _snapshot(row)
    if s.fixed:
        with pytest.raises(Exception, match=r"\w"):
            content.take_down(db, rep)
        return
    assert content.take_down(db, rep, "test") is True
    db.flush()
    assert _snapshot(row) != before, "taking it down changed nothing"
    if s.hide is None:
        left = " ".join(t["text"] for t in content.words(db, s, row))
        assert WORDS not in left, left
    held = db.query(Removed).one()
    assert WORDS not in (held.sealed or "")
    assert content.view(db, rep)["state"] == "removed"
    if s.final:
        assert content.put_back(db, rep) is False
        return
    assert content.put_back(db, rep) is True
    db.flush()
    db.refresh(row)
    after = _snapshot(row)
    assert {k: after[k] for k in (*s.text, *s.keep)} == {k: before[k] for k in (*s.text, *s.keep)}
    assert db.query(Removed).one().sealed == ""
