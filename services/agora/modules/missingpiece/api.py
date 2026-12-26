"""Functions other modules may call."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import contact, followup, replicate
from .models import (
    MPPing,
    MPRequest,
    MPSettings,
    Opportunity,
    OpportunityAsk,
    ReplicationChallenge,
    ReplicationResult,
    TeamInvite,
)


def badges_for(db: Session, subject_kind: str, subject_id: str) -> list[str]:
    """Reproducibility badges for a post / paper / registry record, e.g. ["reproducible"]."""
    return replicate.subject_badges(db, subject_kind, subject_id)


def widen_due(db: Session, now: datetime | None = None) -> int:
    """For a scheduler: ping the next batch for unanswered requests. Returns number of requests widened."""
    return followup.widen_due(db, now)


def follow_up(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily job: ask authors once after a week whether it worked out; close requests left open for 60 days."""
    return followup.follow_up(db, now)


# `missingpiece.widen_due` (hourly) is registered in agora/jobs.py.
PERIODIC_JOBS = [("missingpiece.follow_up", follow_up, 86_400)]


def export_user_data(db: Session, user_id: str) -> dict:
    def rows(model, col):
        return [{c.name: getattr(r, c.name) for c in model.__table__.columns}
                for r in db.execute(select(model).where(col == user_id)).scalars().all()
                if getattr(r, "status", "") != contact.WITHHELD]  # nobody is told that an ask was kept from them

    return {
        "requests": rows(MPRequest, MPRequest.author_id),
        "pings_received": rows(MPPing, MPPing.user_id),
        "suggestions_made": [{"request_id": p.request_id, "created_at": p.created_at} for p in db.scalars(
            select(MPPing).where(MPPing.referred_by == user_id))],
        "settings": rows(MPSettings, MPSettings.user_id),
        "opportunities": rows(Opportunity, Opportunity.poster_id),
        "team_asks_received": rows(OpportunityAsk, OpportunityAsk.user_id),
        # who was asked is theirs to tell: only the ones who said yes are named
        "team_asks_sent": [{"opportunity_id": a.opportunity_id, "created_at": a.created_at,
                            "interested_user_id": a.user_id if a.status == "interested" else None}
                           for a in db.scalars(select(OpportunityAsk).where(OpportunityAsk.asker_id == user_id))],
        "team_invites": rows(TeamInvite, TeamInvite.user_id),
        "team_invites_sent": rows(TeamInvite, TeamInvite.inviter_id),
        "replication_challenges": rows(ReplicationChallenge, ReplicationChallenge.owner_id),
        "replication_results": rows(ReplicationResult, ReplicationResult.user_id),
    }


def delete_user_data(db: Session, user_id: str) -> None:
    req_ids = list(db.execute(select(MPRequest.id).where(MPRequest.author_id == user_id)).scalars().all())
    if req_ids:
        db.execute(delete(MPPing).where(MPPing.request_id.in_(req_ids)))
        db.execute(delete(MPRequest).where(MPRequest.id.in_(req_ids)))
    db.execute(delete(MPPing).where(MPPing.user_id == user_id))
    db.execute(update(MPPing).where(MPPing.referred_by == user_id).values(referred_by=None))
    db.execute(update(MPRequest).where(MPRequest.helper_id == user_id).values(helper_id=None))
    db.execute(delete(MPSettings).where(MPSettings.user_id == user_id))
    db.execute(delete(TeamInvite).where((TeamInvite.user_id == user_id) | (TeamInvite.inviter_id == user_id)))
    db.execute(delete(ReplicationResult).where(ReplicationResult.user_id == user_id))
    db.execute(delete(OpportunityAsk).where((OpportunityAsk.user_id == user_id) | (OpportunityAsk.asker_id == user_id)
               | OpportunityAsk.opportunity_id.in_(select(Opportunity.id).where(Opportunity.poster_id == user_id))))
    db.execute(delete(Opportunity).where(Opportunity.poster_id == user_id))
    for c in db.execute(select(ReplicationChallenge).where(ReplicationChallenge.owner_id == user_id)).scalars().all():
        db.execute(delete(ReplicationResult).where(ReplicationResult.challenge_id == c.id))
        db.delete(c)
    db.flush()
