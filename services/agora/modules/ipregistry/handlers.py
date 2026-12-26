from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict) -> None:
    if payload.get("user_id"):
        api.delete_user_data(db, payload["user_id"])


@subscribe("governance.dispute_resolved")
def on_dispute_resolved(db: Session, payload: dict) -> None:
    if payload.get("subject_kind") == "ipregistry_title" and payload.get("subject_id"):
        api.on_dispute_resolved(db, payload["subject_id"], payload["dispute_id"], bool(payload.get("resolved")),
                                str(payload.get("outcome") or ""))
