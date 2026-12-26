from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, ground, service
from .models import ScoreProposal
from .parties import admins


def _by_session(db: Session, payload: dict) -> ScoreProposal | None:
    sid = payload.get("session_id")
    pid = db.scalar(select(ScoreProposal.id).where(ScoreProposal.session_id == sid)) if sid else None
    return service.lock(db, pid) if pid else None


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict) -> None:
    if payload.get("user_id"):
        api.delete_user_data(db, payload["user_id"])


@subscribe("group.archived")
def on_group_archived(db: Session, payload: dict) -> None:
    if payload.get("group_id"):
        api.close_for_group(db, payload["group_id"])


@subscribe("neutralground.wiped")
def on_ground_wiped(db: Session, payload: dict) -> None:
    """The room ended by itself (time limit) or was wiped from the Neutral Ground page."""
    if ground.is_acting(db):
        return
    p = _by_session(db, payload)
    if p is not None and p.status in ("open", "scored", "released", "failed"):
        service.after_wipe(db, p, None)


@subscribe("neutralground.export_released")
def on_export_released(db: Session, payload: dict) -> None:
    """The second signature was given on the Neutral Ground page instead of here."""
    if ground.is_acting(db):
        return
    p = _by_session(db, payload)
    if p is None or p.status != "scored" or p.export_id != payload.get("export_id"):
        return
    readers = admins(db, p.data_group_id) or admins(db, p.model_group_id)
    if readers:
        service.settle_release(db, p, readers[0])
