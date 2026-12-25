"""Thin port to Neutral Ground (`neutralground.api`)."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy.orm import Session

_BUSY = "score_acting"


def ng() -> Any:
    from agora.modules.neutralground import api as ng_api

    return ng_api


def call(db: Session, fn: str, *args: Any) -> dict:
    return getattr(ng(), fn)(db, *args)


@contextmanager
def acting(db: Session) -> Iterator[None]:
    """While Score itself drives the ground, its own event handlers stay quiet (`is_acting`)."""
    before = db.info.get(_BUSY)
    db.info[_BUSY] = True
    try:
        yield
    finally:
        db.info[_BUSY] = before


def is_acting(db: Session) -> bool:
    return bool(db.info.get(_BUSY))
