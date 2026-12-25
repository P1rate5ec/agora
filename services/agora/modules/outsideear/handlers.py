from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        from . import api

        api.delete_user_data(db, uid)


@subscribe("user.banned")
@subscribe("user.deactivated")
def on_user_away(db: Session, payload: dict[str, Any]) -> None:
    """A suspended or paused account: its questions close, waiting offers move on, conversations end after a while."""
    uid = payload.get("user_id")
    if uid:
        from . import lifecycle

        lifecycle.stand_down(db, uid)
