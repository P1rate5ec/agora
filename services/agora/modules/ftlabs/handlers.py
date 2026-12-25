from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.events import subscribe

from . import api, sources, training
from .models import TrainingJob
from .service import PURGE
from .storage import model_key


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict) -> None:
    if payload.get("user_id"):
        api.delete_user_data(db, payload["user_id"])


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict) -> None:
    if payload.get("user_id") and payload.get("group_id"):
        sources.on_person_left(db, payload["user_id"], payload["group_id"])


@sideeffects.handler(PURGE)
def _remove_files(db: Session, payload: dict) -> None:
    """Delete files on the training computer (after the commit, safe to repeat)."""
    backend = training.get_backend()
    eid = payload["engagement_id"]
    data = getattr(backend, "data", None)
    if data is not None and (payload.get("everything") or payload.get("data_only")):
        data.delete(eid)
    if payload.get("everything"):
        jobs = db.scalars(select(TrainingJob.id).where(TrainingJob.engagement_id == eid)).all()
        for jid in jobs:
            _remove_model(backend, eid, jid)
        return
    if payload.get("source_id") and data is not None:
        data.delete(eid, payload["source_id"])
    for jid in payload.get("job_ids") or []:
        _remove_model(backend, eid, jid)


def _remove_model(backend, eid: str, jid: str) -> None:
    backend.store.delete_tree(model_key(eid, jid))
    forget = getattr(backend, "forget", None)
    if forget is not None:
        forget(jid)
