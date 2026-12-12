"""One member's posts, as the viewer may see them (GET /feed/users/{user_id}/posts).

The list of candidate posts comes from Agora's own index (`feed_posts`: posts written through Agora and posts the
engine's webhook reported); every page is then re-read from the engine with the VIEWER's own token, so the engine
decides the audience (followers-only, direct). Agora's rules come first and answer like a missing member (404): the
author's profile must be visible to the viewer (profile.api.visible_profile: blocks, removed accounts, younger members
to signed-out viewers), no block either way and the teen-pair rule (moderation.api.may_reach). A member the viewer
muted gets an empty list with `muted: true` (the viewer's own setting; the author is never told)."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from agora.core.errors import NotFound
from agora.core.models import User

from . import interactions, paging, service
from .models import FeedPost

log = logging.getLogger(__name__)


def _may_see_author(db: Session, viewer: User, author: User) -> bool:
    if author.status != "active":
        return False
    if author.id == viewer.id:
        return True
    try:
        from agora.modules.profile.api import visible_profile

        if visible_profile(db, author.id, viewer.id) is None:
            return False
    except Exception:  # noqa: BLE001 - fail closed
        log.warning("safety_check_failed check=visible_profile")
        return False
    mod = service._moderation_api()
    if mod is None:
        return True
    try:
        return bool(mod.may_reach(db, viewer.id, author.id))
    except Exception:  # noqa: BLE001 - fail closed
        log.warning("safety_check_failed check=may_reach")
        return False


def _after(db: Session, author_id: str, max_id: str | None) -> Any:
    """Keyset condition: posts older than the cursor post (posted_at, status_id), within this author's posts."""
    if not max_id:
        return None
    row = db.execute(select(FeedPost).where(FeedPost.status_id == max_id, FeedPost.user_id == author_id)).scalar_one_or_none()
    if row is None or row.posted_at is None:
        return FeedPost.status_id == "\x00"  # unknown cursor: nothing (never another member's position)
    return or_(FeedPost.posted_at < row.posted_at, and_(FeedPost.posted_at == row.posted_at, FeedPost.status_id < row.status_id))


def posts_of(db: Session, viewer: User, author_id: str, limit: int, max_id: str | None) -> dict[str, Any]:
    author = db.get(User, author_id)
    if author is None or not _may_see_author(db, viewer, author):
        raise NotFound("user not found")
    if not viewer.mastodon_account_id:
        return {"items": [], "feed_linked": False, "muted": False, "next_max_id": None}
    if author.id != viewer.id and author.id in service._muted(db, viewer.id):
        return {"items": [], "feed_linked": True, "muted": True, "next_max_id": None}
    limit = paging.clamp(limit)
    stmt = select(FeedPost).where(FeedPost.user_id == author.id, FeedPost.posted_at.is_not(None))
    cond = _after(db, author.id, max_id)
    if cond is not None:
        stmt = stmt.where(cond)
    rows = list(db.execute(stmt.order_by(FeedPost.posted_at.desc(), FeedPost.status_id.desc()).limit(limit + 1)).scalars())
    more, rows = len(rows) > limit, rows[:limit]
    fresh = paging._reread(viewer, [r.status_id for r in rows])
    # The engine's copy must still be this author's (an index row never decides who wrote a post).
    statuses = [fresh[r.status_id] for r in rows if r.status_id in fresh
                and str(fresh[r.status_id].get("account_id")) == str(author.mastodon_account_id)]
    items = interactions.decorate(db, viewer, service.enrich(db, statuses, viewer.id))
    return {"items": items, "feed_linked": True, "muted": False,
            "next_max_id": rows[-1].status_id if more and rows else None}
