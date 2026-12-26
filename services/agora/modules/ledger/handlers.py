from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import agreements, api


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict[str, Any]) -> None:
    agreements.person_left(db, payload["user_id"], payload["group_id"])


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("user_id"):
        api.delete_user_data(db, payload["user_id"])
