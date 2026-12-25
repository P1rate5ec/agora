"""One row per key, also when two requests create it at the same moment."""
from __future__ import annotations

from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.db import Base

T = TypeVar("T", bound=Base)


def get_or_create(db: Session, model: type[T], key: dict[str, str], defaults: dict[str, object]) -> T:
    """The row for `key`, locked for this transaction. The loser of a create race gets the winner's row, not a 500."""
    q = select(model).filter_by(**key).with_for_update().execution_options(populate_existing=True)
    row = db.execute(q).scalar_one_or_none()
    if row is not None:
        return row
    row = model(**key, **defaults)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        return db.execute(q).scalar_one()
    return row
