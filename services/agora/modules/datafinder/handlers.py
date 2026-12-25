from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import privacy, service


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("user_id"):
        privacy.delete_user_data(db, payload["user_id"])


@subscribe("user.banned")
@subscribe("user.deactivated")
def on_user_gone(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("user_id"):
        privacy.withdraw_user(db, payload["user_id"])


@subscribe("moderation.blocked")
def on_blocked(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("blocker_id") and payload.get("blocked_id"):
        service.close_blocked(db, payload["blocker_id"], payload["blocked_id"])


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("group_id"):
        privacy.retire_if_empty(db, payload["group_id"])


@subscribe("group.archived")
def on_group_archived(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("group_id"):
        privacy.retire_group(db, payload["group_id"])
