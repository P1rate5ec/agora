"""Functions other modules may call."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.models import User

from . import classic, service
from .models import FeedDeadEnd, FeedLinkState, FeedPost
from .ranking import Weights
from .vectors import reembed_stale

__all__ = ["PERIODIC_JOBS", "Weights", "delete_user_data", "export_user_data", "index_status", "rank_for_you",
           "reembed_stale"]


def index_status(db: Session, status: dict[str, Any]) -> FeedPost | None:
    """Index a status ({status_id|id, account_id, text, created_at, visibility}) with an embedding."""
    return service.index_status(db, status)


def rank_for_you(db: Session, user_id: str, limit: int = 40, weights: Weights | None = None) -> list[dict[str, Any]]:
    user = db.get(User, user_id)
    return classic.rank_for_you(db, user, limit, weights) if user else []


def needs_reconnect(db: Session, user_id: str) -> bool:
    """True when the feed engine refused the member's own stored token (expired or revoked) and they have not
    connected again since: the account module reports it so the app can offer "Reconnect your feed"."""
    from . import reconnect

    return reconnect.needs_reconnect(db, user_id)


def post_as_member(db: Session, user_id: str, text: str) -> str:
    """A public Home post as the member, on behalf of a human who approved it; every check of the compose box applies.
    Returns the status id."""
    from agora.core.errors import NotFound

    from . import interactions

    user = db.get(User, user_id)
    if user is None:
        raise NotFound("user not found")
    return str(interactions.compose(db, user, text)["status_id"])


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    posts = db.execute(select(FeedPost).where(FeedPost.user_id == user_id)).scalars().all()
    ends = db.execute(select(FeedDeadEnd).where(FeedDeadEnd.author_id == user_id)).scalars().all()
    from .foryou import prefs

    link = db.execute(select(FeedLinkState).where(FeedLinkState.user_id == user_id)).scalar_one_or_none()
    return {
        "for_you": prefs.export(db, user_id),
        "link_state": {"needs_reconnect": link.needs_reconnect, "reason": link.reason,
                       "marked_at": link.marked_at} if link else None,
        "posts": [{"status_id": p.status_id, "text": p.text, "visibility": p.visibility, "posted_at": p.posted_at} for p in posts],
        "dead_ends": [{"id": d.id, "title": d.title, "body": d.body, "methods": d.methods, "visibility": d.visibility,
                       "created_at": d.created_at} for d in ends],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    db.execute(delete(FeedPost).where(FeedPost.user_id == user_id))
    db.execute(delete(FeedDeadEnd).where(FeedDeadEnd.author_id == user_id))
    db.execute(delete(FeedLinkState).where(FeedLinkState.user_id == user_id))  # review L4
    from sqlalchemy import update

    from .foryou import prefs

    prefs.erase(db, user_id)

    from .models import FeedDiscussion

    db.execute(update(FeedDiscussion).where(FeedDiscussion.created_by == user_id).values(created_by=""))  # shared group stays
    db.flush()


def posting_times(db: Session) -> list[tuple[str, datetime]]:
    """(member id, when) for each post that is not a direct message, for the anonymous launch totals (staffaudit/launch.py). No text."""
    return [(u, at) for u, at in db.execute(select(FeedPost.user_id, FeedPost.posted_at).where(
        FeedPost.user_id.is_not(None), FeedPost.posted_at.is_not(None), FeedPost.visibility != "direct"))]


PERIODIC_JOBS = [("feed.reembed_stale", reembed_stale, 60)]
