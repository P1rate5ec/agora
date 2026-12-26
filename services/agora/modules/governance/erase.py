"""Account deletion: the group's decisions stay, the person who took part does not.

A vote keeps counting under a random mark, so a result never changes afterwards. Someone who had not voted yet leaves
the count of an open vote, so the others can still reach the quorum."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import disputes
from .models import GovCharter, GovDispute, GovMediationNote, GovMediator, GovProposal, GovVote

GONE = "deleted"
REMOVED = "[deleted]"
UNSETTLED = ("awaiting_mediator", "mediation")


def swap(value: Any, old: str, new: str) -> Any:
    """`value` (JSON) with the exact string `old` replaced everywhere, keys included."""
    if isinstance(value, dict):
        return {(new if k == old else k): swap(v, old, new) for k, v in value.items()}
    if isinstance(value, list):
        return [swap(v, old, new) for v in value]
    return new if value == old else value


def _votes(db: Session, user_id: str) -> None:
    marks: dict[str, str] = {}
    for v in db.scalars(select(GovVote).where(GovVote.user_id == user_id)):
        v.user_id = marks[v.proposal_id] = f"{GONE}:{v.id}"[:64]
    for p in db.scalars(select(GovProposal)):
        if p.status == "open" and p.action == "admit_member" and (p.payload or {}).get("user_id") == user_id:
            p.status, p.closed_at = "cancelled", utcnow()  # nobody left to admit
        if user_id in (p.eligible or []):
            mark = marks.get(p.id)
            p.eligible = [mark if u == user_id else u for u in p.eligible if u != user_id or mark]
        if p.proposer_id == user_id:
            p.proposer_id = GONE
        for field in ("payload", "handler_result"):
            before = getattr(p, field) or {}
            after = swap(before, user_id, GONE)
            if after != before:
                setattr(p, field, after)
    for c in db.scalars(select(GovCharter).where(GovCharter.adopted_by == user_id)):
        c.adopted_by = GONE


def _disputes(db: Session, user_id: str) -> None:
    db.execute(delete(GovMediationNote).where(GovMediationNote.mediator_id == user_id))
    db.execute(delete(GovMediator).where(GovMediator.user_id == user_id))
    for d in db.scalars(select(GovDispute)):
        party = user_id in (d.parties or [])
        if d.opened_by == user_id:
            d.opened_by, d.statement = GONE, REMOVED
        if party:
            d.parties = swap(d.parties, user_id, GONE)
            d.responses = swap(d.responses or {}, user_id, GONE)
        if d.mediator_id == user_id:
            d.mediator_id = None
            if d.status == "mediation":  # someone neutral starts again
                d.status, d.resolution, d.responses = "awaiting_mediator", "", {}
        if d.status not in UNSETTLED:
            continue
        if party:  # they can no longer agree to anything: the same end as "no"
            disputes._escalate_to_arbitration(db, d)
        elif d.mediator_id is None:
            disputes._assign_mediator(db, d)


def forget(db: Session, user_id: str) -> None:
    _votes(db, user_id)
    _disputes(db, user_id)
    db.flush()
