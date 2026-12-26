"""Account and safety changes. All are state-based and safe to run twice (failed ones are retried)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import service


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    if uid := payload.get("user_id"):
        service.erase_user(db, uid)


@subscribe("user.banned")
def on_user_banned(db: Session, payload: dict[str, Any]) -> None:
    if uid := payload.get("user_id"):
        service.on_banned(db, uid)


@subscribe("moderation.blocked")
def on_blocked(db: Session, payload: dict[str, Any]) -> None:
    a, b = payload.get("blocker_id"), payload.get("blocked_id")
    if a and b:
        service.drop_between(db, a, b)
