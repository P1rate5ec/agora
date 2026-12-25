from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, safety


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        api.delete_user_data(db, uid)


@subscribe("moderation.blocked")
def on_blocked(db: Session, payload: dict[str, Any]) -> None:
    a, b = payload.get("blocker_id"), payload.get("blocked_id")
    if a and b:
        safety.end_between(db, a, b)


@subscribe("user.banned")
@subscribe("user.deactivated")
@subscribe("account.deletion_scheduled")
def on_user_inactive(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        safety.stop_user(db, uid)


@subscribe("account.age_hold")
def on_age_hold(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("held") and payload.get("user_id"):
        safety.stop_user(db, payload["user_id"])
