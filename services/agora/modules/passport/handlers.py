"""Event subscriptions. `user.deleted` runs even while the module is switched off."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import service


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("user_id"):
        service.erase_user(db, str(payload["user_id"]))


@subscribe("byoagent.revoked")
def on_agent_revoked(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("agent_id"):
        service.agent_stopped(db, str(payload["agent_id"]))
