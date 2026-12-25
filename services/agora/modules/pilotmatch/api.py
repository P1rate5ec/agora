"""Functions other modules may call."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import upkeep
from .models import PMCheckin, PMFeedback, PMInvite, PMOptIn, PMPilot


def tick(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily job: close pilots past their end, expire unanswered invites and refill, remind labs to give feedback."""
    return upkeep.tick(db, now)


PERIODIC_JOBS = [("pilotmatch.tick", tick, 86_400)]


def _rows(db: Session, model, col, uid: str) -> list[dict]:
    return [{c.name: getattr(r, c.name) for c in model.__table__.columns}
            for r in db.execute(select(model).where(col == uid)).scalars()]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return {"pilots": _rows(db, PMPilot, PMPilot.maker_id, user_id),
            "checkins": _rows(db, PMCheckin, PMCheckin.author_id, user_id),
            "feedback": _rows(db, PMFeedback, PMFeedback.author_id, user_id),
            "accepted_invites": _rows(db, PMInvite, PMInvite.accepted_by, user_id),
            "lab_settings": _rows(db, PMOptIn, PMOptIn.set_by, user_id)}


def delete_user_data(db: Session, user_id: str) -> None:
    for p in db.execute(select(PMPilot).where(PMPilot.maker_id == user_id)).scalars():
        ids = list(db.execute(select(PMInvite.id).where(PMInvite.pilot_id == p.id).with_for_update()).scalars())  # an answer first
        if ids:
            db.execute(delete(PMCheckin).where(PMCheckin.invite_id.in_(ids)))
            db.execute(delete(PMFeedback).where(PMFeedback.invite_id.in_(ids)))
            db.execute(delete(PMInvite).where(PMInvite.id.in_(ids)))
        db.delete(p)
    db.execute(delete(PMCheckin).where(PMCheckin.author_id == user_id))
    db.execute(delete(PMFeedback).where(PMFeedback.author_id == user_id))
    for inv in db.execute(select(PMInvite).where(PMInvite.accepted_by == user_id)).scalars():  # the lab keeps its agreement
        inv.accepted_by, inv.agreement = None, {k: v for k, v in (inv.agreement or {}).items() if k != "accepted_by"} or None
    db.execute(update(PMOptIn).where(PMOptIn.set_by == user_id).values(set_by=""))
    db.flush()
