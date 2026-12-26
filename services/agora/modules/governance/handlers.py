from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import disputes, erase


@subscribe("governance.vote_closed")
def _on_vote_closed(db: Session, payload: dict[str, Any]) -> None:
    disputes.on_vote_closed(db, payload)


@subscribe("user.deleted")
def _on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    erase.forget(db, payload["user_id"])
