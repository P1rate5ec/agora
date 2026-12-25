from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, labs


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        api.delete_user_data(db, uid)


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict[str, Any]) -> None:
    gid, uid = payload.get("group_id"), payload.get("user_id")
    if gid and uid:
        labs.signer_left(db, gid, uid)
