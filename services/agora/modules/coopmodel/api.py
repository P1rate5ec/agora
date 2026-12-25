"""Functions other modules may call."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import access, exits, service
from .models import (
    CMContribution,
    CMCoop,
    CMDecision,
    CMInvite,
    CMMember,
    CMModelVersion,
    CMRound,
)

PERIODIC_JOBS = [("coopmodel.finish_due", exits.finish_due, 3600)]


def ownership(db: Session, version_id: str) -> dict[str, Any] | None:
    """{version_id, coop_id, shares_bps: {group_id: bps}, total_bps: 10000} for a model version."""
    v = db.get(CMModelVersion, version_id)
    return {"version_id": v.id, "coop_id": v.coop_id, "shares_bps": v.shares, "total_bps": sum(v.shares.values())} if v else None


def revenue_statement(db: Session, version_id: str, amount_minor: int) -> dict[str, Any] | None:
    """Pure computation of a distribution (no money moves, nothing stored)."""
    v = db.get(CMModelVersion, version_id)
    coop = db.get(CMCoop, v.coop_id) if v else None
    if v is None or coop is None:
        return None
    reserve, lines = service.split(coop, v, amount_minor)
    assert reserve + sum(x["amount_minor"] for x in lines) == amount_minor
    return {"reserve_minor": reserve, "lines": lines, "statement": service.STATEMENT}


# Columns that hold a person's id. Everything else in these tables belongs to the member groups.
_PERSONAL = ((CMCoop, "created_by"), (CMMember, "rep_user_id"), (CMContribution, "submitted_by"),
             (CMInvite, "user_id"), (CMInvite, "invited_by"), (CMDecision, "proposer_id"), (CMRound, "reported_by"))


def _rows(db: Session, model, col: str, uid: str) -> list[dict]:
    return [{c.name: getattr(r, c.name) for c in model.__table__.columns}
            for r in db.execute(select(model).where(getattr(model, col) == uid)).scalars()]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    def ids(model, col: str, keys: tuple[str, ...]) -> list[dict]:
        return [{k: r[k] for k in keys} for r in _rows(db, model, col, user_id)]

    return {"statement": service.STATEMENT, "coops_created": _rows(db, CMCoop, "created_by", user_id),
            "memberships_as_rep": _rows(db, CMMember, "rep_user_id", user_id),
            "contributions": _rows(db, CMContribution, "submitted_by", user_id),
            "invitations_received": ids(CMInvite, "user_id", ("id", "coop_id", "status", "created_at")),
            "invitations_sent": ids(CMInvite, "invited_by", ("id", "coop_id", "status", "created_at")),
            "votes_opened": ids(CMDecision, "proposer_id", ("id", "coop_id", "action", "title", "status", "created_at")),
            "results_recorded": ids(CMRound, "reported_by", ("id", "coop_id", "number", "reported_sha256", "note"))}


def delete_user_data(db: Session, user_id: str) -> None:
    """The co-op's records stay (they belong to the member groups); the person is taken out of all of them. Seats they
    held become empty and their groups' admins are asked for a new representative."""
    led = list(db.execute(select(CMMember.coop_id).where(CMMember.rep_user_id == user_id, CMMember.status == "active")).scalars())
    for cid in sorted(set(led)):  # while the id is still there: `settle` finds the seat empty and tells the admins
        exits.vacate(db, access.lock_coop(db, cid), user_id)
    for i in db.execute(select(CMInvite).where(CMInvite.user_id == user_id)).scalars():
        db.delete(i)
    for d in db.execute(select(CMDecision)).scalars():
        if user_id in (d.voters or {}):  # keep which group had a vote, not who cast it
            d.voters = {("deleted:" + g if u == user_id else u): g for u, g in d.voters.items()}
    for model, col in _PERSONAL:
        for r in db.execute(select(model).where(getattr(model, col) == user_id)).scalars():
            setattr(r, col, "" if model is CMMember else "deleted")
    db.flush()
