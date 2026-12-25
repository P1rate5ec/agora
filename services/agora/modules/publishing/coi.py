"""Conflicts of interest: who may not review or decide on a manuscript.

The exact reason goes to the conflict log, which only admins can read (GET /publishing/admin/conflicts). Members get
one neutral sentence: "connected to an author" or "blocked" would tell them something private about someone else."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups

from .models import PubCoiLog

NEUTRAL_INVITE = "this person cannot be invited to review this manuscript"
NEUTRAL_SELF = ("you may have a conflict of interest with this paper, so someone else has to handle it. Reasons can be a "
                "shared group, paper or connection, or somebody's privacy choices")


def conflict_reason(db: Session, person_id: str, author_user_ids: set[str], group_id: str | None = None) -> str | None:
    """Why `person_id` may not review/decide on work by these authors (None = no conflict found). For the log only.
    Checks: is an author, member of the authors' group, connected to an author, shares a co-author key with any
    author (`matching.api.coauthor_conflict`: a neutral reason when a member opted out), or blocked either way."""
    # Conflict checks fail closed: moderation and requests are core modules (always present); an error is an error.
    from agora.modules.moderation import api as moderation_api
    from agora.modules.requests import api as requests_api

    if person_id in author_user_ids:
        return "is an author"
    if group_id and groups.is_member(db, group_id, person_id):
        return "member of the authors' group"
    if moderation_api.blocked_ids(db, person_id) & author_user_ids:
        return "blocked relationship with an author"
    if author_user_ids & set(requests_api.connections_of(db, person_id)):
        return "connected to an author"
    # words the reason for members who opted out; fails closed
    from agora.modules.matching import api as matching_api

    return matching_api.coauthor_conflict(db, person_id, sorted(author_user_ids), "an author")


def log_conflict(db: Session, ms_id: str | None, user_id: str, role: str, reason: str, journal_id: str | None = None) -> None:
    """Record a conflict once. Written in its own short transaction so the record survives the request failing
    (a refused invitation rolls the request's transaction back)."""
    from agora.core.db import session_factory

    own = session_factory()()
    try:
        same = own.scalar(select(PubCoiLog.id).where(
            PubCoiLog.manuscript_id == ms_id, PubCoiLog.user_id == user_id, PubCoiLog.role == role,
            PubCoiLog.journal_id == journal_id, PubCoiLog.reason == reason[:300]).limit(1))
        if same is None:
            own.add(PubCoiLog(manuscript_id=ms_id, journal_id=journal_id, user_id=user_id, role=role, reason=reason[:300]))
            own.commit()
    finally:
        own.close()


def staff_list(db: Session, limit: int = 200) -> list[dict[str, Any]]:
    rows = db.scalars(select(PubCoiLog).order_by(PubCoiLog.created_at.desc()).limit(limit))
    return [{"id": r.id, "manuscript_id": r.manuscript_id, "journal_id": r.journal_id, "user_id": r.user_id,
             "role": r.role, "reason": r.reason, "at": r.created_at.isoformat()} for r in rows]
