"""Event subscriptions: a member leaving a group starts a private exit interview; account deletion erases."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import interview, lifecycle


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict) -> None:
    if payload.get("group_id") and payload.get("user_id"):
        interview.start(db, payload["group_id"], payload["user_id"])


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict) -> None:
    if payload.get("user_id"):
        lifecycle.delete_user_data(db, payload["user_id"])
