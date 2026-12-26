"""Background work and counts (both only run/answer while the module is on)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import ladder
from .models import AuditEvent, Escalation, Expert

REFRESH_AFTER = timedelta(days=1)
REFRESH_BATCH = 200


def refresh_evidence(db: Session, now: datetime | None = None) -> int:
    """Recompute paper evidence a day old: works that were removed or are no longer verified stop counting."""
    now = now or utcnow()
    rows = db.execute(select(Expert).where(Expert.updated_at < now - REFRESH_AFTER)
                      .order_by(Expert.updated_at).limit(REFRESH_BATCH)).scalars().all()
    for ex in rows:
        ex.evidence = ladder.compute_evidence(db, ex.user_id, list(ex.fields or []))
        ex.updated_at = now
    ladder.embed_experts(list(rows))
    db.flush()
    return len(rows)


def stats(db: Session, days: int = 30) -> dict[str, Any]:
    """Counts only: did questions get answered? Never ids or content."""
    since = utcnow() - timedelta(days=days)
    states = dict(db.execute(select(Escalation.state, func.count()).where(Escalation.created_at >= since)
                             .group_by(Escalation.state)).all())
    acts = dict(db.execute(select(AuditEvent.action, func.count()).where(
        AuditEvent.created_at >= since, AuditEvent.action.in_(("claimed", "no_show", "released", "reported")))
        .group_by(AuditEvent.action)).all())
    helpful = db.execute(select(func.count()).select_from(Escalation).where(
        Escalation.created_at >= since, Escalation.helpful.is_(True))).scalar_one()
    experts = db.execute(select(func.count()).select_from(Expert).where(Expert.available.is_(True))).scalar_one()
    return {"days": days, "asked": sum(states.values()), "by_state": states,
            "answered": sum(states.get(s, 0) for s in ("answered", "accepted", "rejected")),
            "no_one_available": states.get("expired", 0), "claims": acts.get("claimed", 0),
            "no_shows": acts.get("no_show", 0), "given_back": acts.get("released", 0),
            "reports": acts.get("reported", 0), "marked_helpful": helpful, "available_experts": experts}
