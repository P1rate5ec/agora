"""Functions other modules may call. See README.md."""
from __future__ import annotations

from sqlalchemy import Text, cast, or_, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import service
from .models import ScoreProposal
from .parties import tell
from .sheet import validate_schema, validate_sheet  # noqa: F401 - re-export

DELETED = "deleted"


def released_sheet(db: Session, proposal_id: str) -> dict | None:
    """The released sheet (numbers only) or None. Caller checks the viewer: public sheets are open to all."""
    p = db.get(ScoreProposal, proposal_id)
    if p is None or not service.released(p):
        return None
    return {**service.public_dict(p), "visibility": p.visibility, "model_group_id": p.model_group_id,
            "data_group_id": p.data_group_id}


def _touching(db: Session, user_id: str) -> list[ScoreProposal]:
    """Proposals this account made or approved. Approvals are a small JSON object, matched as text in SQL (memberships
    may already be gone when an account is deleted)."""
    return list(db.execute(select(ScoreProposal).where(or_(
        ScoreProposal.proposed_by == user_id, cast(ScoreProposal.approvals, Text).contains(user_id, autoescape=True),
    )).order_by(ScoreProposal.created_at)).scalars())


def export_user_data(db: Session, user_id: str) -> dict:
    rows = _touching(db, user_id)

    def short(p: ScoreProposal) -> dict:
        return {"id": p.id, "title": p.title, "status": p.status, "metrics": p.metrics}

    return {"proposed": [short(p) for p in rows if p.proposed_by == user_id],
            "approved": [short(p) for p in rows if user_id in (p.approvals or {}).values()]}


def delete_user_data(db: Session, user_id: str) -> None:
    """The proposals belong to the two groups and stay; this account's id does not."""
    for p in _touching(db, user_id):
        if p.proposed_by == user_id:
            p.proposed_by = DELETED
        if user_id in (p.approvals or {}).values():
            p.approvals = {g: (DELETED if u == user_id else u) for g, u in p.approvals.items()}
    db.flush()


def close_for_group(db: Session, group_id: str) -> int:
    """A group was archived: open proposals end. (An open room is wiped by its own time limit or an admin.)"""
    rows = db.execute(select(ScoreProposal).where(ScoreProposal.status == "proposed", or_(
        ScoreProposal.model_group_id == group_id, ScoreProposal.data_group_id == group_id)).with_for_update()
        .execution_options(populate_existing=True)).scalars().all()
    for p in rows:
        p.status, p.expires_at = "cancelled", None
    db.flush()
    return len(rows)


def expire_due(db: Session) -> int:
    """Job: end proposals nobody answered. Open rooms expire on Neutral Ground, which tells this module."""
    rows = db.execute(select(ScoreProposal).where(ScoreProposal.status == "proposed",
                                                  ScoreProposal.expires_at <= utcnow())
                      .order_by(ScoreProposal.id).limit(500).with_for_update()
                      .execution_options(populate_existing=True)).scalars().all()
    for p in rows:
        p.status, p.expires_at = "expired", None
        tell(db, p, "score.closed", "A score proposal ran out of time",
             [s for s, g in (("model", p.model_group_id), ("data", p.data_group_id)) if service.shown_to(p, g)])
    db.flush()
    return len(rows)


PERIODIC_JOBS = [("score.expire_due", expire_due, 3600)]
