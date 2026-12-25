from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import cleanup


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    if uid := payload.get("user_id"):
        cleanup.delete_user(db, uid)


@subscribe("user.banned")
def on_user_banned(db: Session, payload: dict[str, Any]) -> None:
    if uid := payload.get("user_id"):
        cleanup.close_for_requester(db, uid)


@subscribe("group.archived")
def on_group_archived(db: Session, payload: dict[str, Any]) -> None:
    if gid := payload.get("group_id"):
        cleanup.close_for_group(db, gid)
