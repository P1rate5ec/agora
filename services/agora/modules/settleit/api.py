"""Functions other modules may call. See README.md."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import common, privacy, runner, view
from .models import SIDispute


def conflict_reasons(db: Session, candidate_id: str, party_a: str, party_b: str) -> list[str]:
    """Why `candidate_id` is not neutral between the two parties (empty list = no detectable ties)."""
    return runner.conflicts(db, candidate_id, party_a, party_b)


def dispute_summary(db: Session, dispute_id: str) -> dict | None:
    """NO access check; claims stay hidden until both are in."""
    d = db.get(SIDispute, dispute_id)
    return view.page(db, d) if d else None


def expire_due(db: Session, now: datetime | None = None) -> int:
    """Lapse disputes nobody answered in time; returns how many changed."""
    now = common.aware(now or utcnow())
    stmt = (select(SIDispute).where(SIDispute.status.in_(("invited", "negotiating", "sealed", "lab_pending")),
                                    SIDispute.deadline_at.is_not(None), SIDispute.deadline_at <= now)
            .with_for_update(skip_locked=True).limit(500))
    return sum(common.expire(db, d, now) for d in db.execute(stmt).scalars().all())


PERIODIC_JOBS = [("settleit.expire_due", expire_due, 3600)]


def export_user_data(db: Session, user_id: str) -> dict:
    return privacy.export_for(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    privacy.delete_for(db, user_id)
