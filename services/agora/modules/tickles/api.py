"""Functions other modules may call."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import canon, privacy, service, views
from .models import Tickle


def canon_of(db: Session, tickle_id: str) -> list[dict[str, Any]]:
    """Accepted entries of a tickle in page order. NO access check: the caller must have checked visibility."""
    return [views.canon_view(c) for c in canon.entries(db, tickle_id)]


def tickles_of_group(db: Session, group_id: str) -> list[dict[str, Any]]:
    """Brief rows for every tickle of a group (public and private). NO access check."""
    rows = db.execute(select(Tickle).where(Tickle.group_id == group_id).order_by(Tickle.created_at)).scalars().all()
    return [views.tickle_view(db, t) for t in rows]


def threshold_for(member_count: int) -> int:
    """Yes votes a proposal needs in a group with this many human members."""
    return service.threshold_for(member_count)


def expire_due(db: Session, now: datetime | None = None) -> int:
    """Reject open proposals older than 14 days; returns how many. Call from a periodic job."""
    return service.expire_due(db, now)


# Picked up by agora.jobs (convention: PERIODIC_JOBS in a module's api.py). The worker calls `expire_due(db, now=now)`.
PERIODIC_JOBS = [("tickles.expire_due", expire_due, 3600)]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return privacy.export_for(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    privacy.delete_for(db, user_id)
