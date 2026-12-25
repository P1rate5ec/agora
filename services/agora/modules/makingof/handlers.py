from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import privacy


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("user_id"):
        privacy.erase(db, payload["user_id"])


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("group_id") and payload.get("user_id"):
        privacy.left_group(db, payload["group_id"], payload["user_id"])
