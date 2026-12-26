"""The launch ("classic") For you: the member's home timeline plus recent public posts, scored by `ranking.py`."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.bridge import get_social_bridge
from agora.core.ids import utcnow
from agora.core.models import User

from . import ranking, service, suggest
from .foryou import pipeline, prefs
from .foryou.params import DEFAULT
from .foryou.scoring import CONTENT_AUDIENCES
from .models import FeedPost
from .vectors import made_now


def _vectors(db: Session, viewer: User, statuses: list[dict[str, Any]]) -> tuple[list[float] | None, dict[str, Any]]:
    """The viewer's research vector and a vector per post. None at all while the member has "use my research profile"
    off. Only public and quiet-public text is ever embedded, within the per-request budget."""
    if not prefs.values(db, viewer.id)["personalize"]:
        return None, {}
    try:
        from agora.modules.matching.api import fingerprint_vector

        vec = fingerprint_vector(db, viewer.id)
    except Exception:  # noqa: BLE001
        vec = None
    if not vec:
        return None, {}
    want = {str(s["id"]): s for s in statuses if s.get("visibility", "public") in CONTENT_AUDIENCES}
    out = {p.status_id: p.embedding for p in db.execute(select(FeedPost).where(
        FeedPost.status_id.in_(list(want)), FeedPost.visibility.in_(CONTENT_AUDIENCES), made_now(FeedPost))).scalars().all()
        if p.embedding is not None} if want else {}
    budget = DEFAULT.embed_budget
    for sid, s in want.items():
        text = str(s.get("text") or "")
        if budget > 0 and sid not in out and text.strip():
            out[sid] = pipeline._embed_cached(text[:5000])
            budget -= 1
    return vec, out


def rank_for_you(db: Session, viewer: User, limit: int = 40, weights: ranking.Weights | None = None,
                 now: datetime | None = None) -> list[dict[str, Any]]:
    acct = service.require_account(viewer)
    social = get_social_bridge()
    size = DEFAULT.page_size  # the engine caps a page, so each source is read page by page
    home_tl = pipeline._paged(lambda limit, max_id: social.home_timeline(acct, limit=limit, max_id=max_id),
                              DEFAULT.following_pages, size)
    in_ids = {str(s["id"]) for s in home_tl}
    public = pipeline._paged(lambda limit, max_id: social.public_timeline(limit=limit, max_id=max_id, as_account=acct),
                             DEFAULT.recent_pages, size)
    cands = [(s, True) for s in home_tl] + [(s, False) for s in public if str(s["id"]) not in in_ids]
    # A plain (not reposted) post in their own timeline means they follow the author.
    followed = {str(s.get("account_id")) for s in home_tl if not s.get("boosted_by_account_id")}
    hidden = suggest.unsuggestable(db, viewer, {str(s.get("account_id") or "") for s, _ in cands}, followed)
    young = prefs.is_minor(db, viewer.id)
    cands = [(s, inn) for s, inn in cands if str(s.get("account_id") or "") not in hidden
             and (inn or not young or not (s.get("sensitive") or s.get("spoiler_text")))]
    vec, vectors = _vectors(db, viewer, [s for s, _ in cands])
    candidates = [ranking.Candidate(status=s, in_network=inn, embedding=vectors.get(str(s["id"])))
                  for s, inn in cands]
    blocked_users = service._blocked(db, viewer.id)
    blocked_accts = set()
    if blocked_users:
        blocked_accts = {a for a in db.execute(select(User.mastodon_account_id).where(
            User.id.in_(blocked_users))).scalars().all() if a}
    top = ranking.rank(candidates, vec, now or utcnow(), acct, blocked_accts, weights, limit)
    enriched = {str(s["id"]): s for s in service.enrich(db, [c.status for c in top], viewer.id)}
    out = []
    for c in top:
        item = enriched.get(str(c.status["id"]))
        if item is not None:
            item["score"] = round(c.score, 4)
            item["in_network"] = c.in_network
            out.append(item)
    return out
