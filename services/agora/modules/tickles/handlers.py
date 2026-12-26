from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, service


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        api.delete_user_data(db, uid)


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict[str, Any]) -> None:
    """A smaller group needs fewer votes: re-count its open proposals."""
    if payload.get("group_id"):
        service.resettle(db, group_id=payload["group_id"])
