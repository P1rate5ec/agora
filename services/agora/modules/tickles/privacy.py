"""Data export and account deletion for Tickles."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import meter, service
from .models import (
    Tickle,
    TickleBranch,
    TickleCanon,
    TickleEvidence,
    TickleEvidenceVote,
    TickleProposal,
    TickleReality,
    TickleRevision,
    TickleVote,
)


def export_for(db: Session, user_id: str) -> dict[str, Any]:
    def rows(model, col):
        return db.execute(select(model).where(col == user_id)).scalars().all()

    return {
        "tickles_started": [{"id": t.id, "title": t.title, "premise": t.premise} for t in rows(Tickle, Tickle.created_by)],
        "proposals": [{"id": p.id, "tickle_id": p.tickle_id, "text": p.text, "status": p.status}
                      for p in rows(TickleProposal, TickleProposal.proposer_id)],
        "canon_entries": [{"tickle_id": r.canon_id, "revision": r.revision, "text": r.text}
                          for r in rows(TickleRevision, TickleRevision.author_id)],
        "votes": [{"proposal_id": v.proposal_id, "vote": v.vote} for v in rows(TickleVote, TickleVote.user_id)],
        "reality_ratings": [{"tickle_id": r.tickle_id, "score": r.score} for r in rows(TickleReality, TickleReality.user_id)],
        "evidence": [{"tickle_id": e.tickle_id, "url": e.url, "title": e.title, "note": e.note}
                     for e in rows(TickleEvidence, TickleEvidence.user_id)],
        "evidence_verdicts": [{"evidence_id": v.evidence_id, "verdict": v.verdict}
                              for v in rows(TickleEvidenceVote, TickleEvidenceVote.user_id)],
    }


def delete_for(db: Session, user_id: str) -> None:
    """Votes, ratings and links go. Words that did not reach the canon are blanked; canon text stays as the group's
    shared work, no longer tied to the person."""
    touched = db.execute(select(TickleProposal.tickle_id).join(TickleVote, TickleVote.proposal_id == TickleProposal.id)
                         .where(TickleVote.user_id == user_id, TickleProposal.status == "open")).scalars().all()
    for model in (TickleVote, TickleReality, TickleEvidenceVote):
        db.execute(delete(model).where(model.user_id == user_id))
    for row in db.execute(select(TickleEvidence).where(TickleEvidence.user_id == user_id)).scalars().all():
        meter.drop(db, row)
    for p in db.execute(select(TickleProposal).where(TickleProposal.proposer_id == user_id)).scalars().all():
        if p.status == "open":
            p.status, p.close_reason = "withdrawn", "withdrawn"
        if p.status != "accepted":
            p.text, p.branch_name = "", ""
        p.proposer_id = "deleted"
    for model, col in ((TickleCanon, "author_id"), (TickleRevision, "author_id"), (TickleBranch, "created_by"),
                       (Tickle, "created_by")):
        for row in db.execute(select(model).where(getattr(model, col) == user_id)).scalars().all():
            setattr(row, col, "deleted")
    db.flush()
    for tid in set(touched):
        t = db.get(Tickle, tid)
        if t is not None:
            service.resettle(db, group_id=t.group_id)
