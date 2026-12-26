"""Functions other modules may call. See README.md."""
from __future__ import annotations

import secrets
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import boards, collecting, rating, service
from .models import Collection, ConflictDeclaration, FVModel, Matchup, Question
from .secrets_store import dec as _dec  # "_" = not gated: export, deletion

fit_bradley_terry = rating.fit


def leaderboard(db: Session, field: str) -> dict:
    """Public aggregates only (rank, model, vendor, rating, ci, votes); `published` False below the minimums."""
    return boards.leaderboard(db, field)


def retire_due(db: Session) -> int:
    """Job: retire questions past their rotation date."""
    return service.retire_due(db)


def collect_due(db: Session, now: datetime | None = None) -> int:
    """Job: fetch the answers staff asked for."""
    return collecting.collect_due(db, now)


def refresh_boards(db: Session, now: datetime | None = None) -> int:
    """Job: recompute rankings older than a day."""
    return boards.refresh(db, now)


# Not named "fieldverdict.*": that pattern belongs to the payments worker (agora.jobs.JOB_GROUPS), and nothing that
# talks to AI models may run beside payment credentials.
PERIODIC_JOBS = [("verdict.collect_due", collect_due, 60), ("verdict.refresh_boards", refresh_boards, 3600)]


def export_user_data(db: Session, user_id: str) -> dict:
    qs = db.scalars(select(Question).where(Question.owner_id == user_id))
    votes = db.scalars(select(Matchup).where(Matchup.voter_id == user_id))
    conflicts = db.scalars(select(ConflictDeclaration).where(ConflictDeclaration.user_id == user_id))
    return {"questions": [{"id": q.id, "field": q.field, "status": q.status, "is_check": q.is_gold,
                           "text": _dec(q.nonce, q.ciphertext, q.id)} for q in qs],
            "votes": [{"matchup_id": m.id, "field": m.field, "status": m.status, "choice": m.choice,
                       "skip_reason": m.skip_reason} for m in votes],
            "conflicts": [c.vendor for c in conflicts]}


def delete_user_data(db: Session, user_id: str) -> None:
    """Questions are the contributor's private work: retired and erased, answers included. Votes stay in the totals under
    a random name that leads back to nobody; votes the member's conflicts kept out stay out."""
    for q in list(db.scalars(select(Question).where(Question.owner_id == user_id))):
        service.erase_question(db, q)
    bad = service.conflicted_vendors(db, user_id)
    tainted = [m.id for m in db.scalars(select(FVModel)) if service.vendor_key(m.vendor) in bad]
    db.execute(update(Matchup).where(Matchup.voter_id == user_id, Matchup.left_model_id.in_(tainted)
                                     | Matchup.right_model_id.in_(tainted)).values(counted=False))
    db.execute(delete(Matchup).where(Matchup.voter_id == user_id, Matchup.status.in_(("open", "void"))))
    db.execute(update(Matchup).where(Matchup.voter_id == user_id).values(voter_id=f"deleted:{secrets.token_hex(12)}"))
    db.execute(update(Collection).where(Collection.requested_by == user_id).values(requested_by="deleted"))
    db.execute(delete(ConflictDeclaration).where(ConflictDeclaration.user_id == user_id))
