from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, service


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict) -> None:
    if payload.get("user_id"):
        api.delete_user_data(db, payload["user_id"])


@subscribe("moderation.blocked")
def on_blocked(db: Session, payload: dict) -> None:
    a, b = payload.get("blocker_id"), payload.get("blocked_id")
    if a and b:
        service.revoke_between(db, a, b)
