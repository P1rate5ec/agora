from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import erasure


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    if uid := payload.get("user_id"):
        erasure.delete_user(db, uid)


@subscribe("user.banned")
def on_user_banned(db: Session, payload: dict[str, Any]) -> None:
    if uid := payload.get("user_id"):
        erasure.close_for_party(db, "user", uid, "party_left")


@subscribe("group.archived")
def on_group_archived(db: Session, payload: dict[str, Any]) -> None:
    if gid := payload.get("group_id"):
        erasure.close_for_party(db, "group", gid, "party_left")


@subscribe("moderation.blocked")
def on_blocked(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("blocker_id") and payload.get("blocked_id"):
        erasure.close_between(db, payload["blocker_id"], payload["blocked_id"])
