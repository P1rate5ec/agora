"""JSON shapes for Questions. Everything here is already filtered by rules.py for one viewer."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ranking, shadow
from .models import Question, QuestionFollow, QuestionPost, QuestionVote
from .rules import Viewer, anonymous_standing, author_card

EXCERPT = 240
COMMENT_SORTS = ("best", "top", "new", "old", "controversial")


def _iso(dt: Any) -> str | None:
    return dt.isoformat() if dt is not None else None


_FENCE = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)  # a fenced block; an unclosed fence runs to the end


def has_code(text: str) -> bool:
    return "```" in (text or "")


def _excerpt(text: str) -> str:
    """Prose only: fenced code blocks are dropped (not flattened into the sentence), inline code keeps its text."""
    t = " ".join(_FENCE.sub(" ", text or "").replace("`", "").split())
    if len(t) <= EXCERPT:
        return t
    cut = t[: EXCERPT - 1]
    if t[EXCERPT - 1] != " " and " " in cut:
        cut = cut.rsplit(" ", 1)[0]  # word boundary
    return cut.rstrip(" ,;:.-") + "…"


def my_votes(db: Session, user_id: str, ids: list[str]) -> dict[str, int]:
    if not ids:
        return {}
    rows = db.execute(select(QuestionVote.target_id, QuestionVote.value).where(
        QuestionVote.user_id == user_id, QuestionVote.target_id.in_(ids)))
    return {t: v for t, v in rows}


def following(db: Session, user_id: str, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    return set(db.scalars(select(QuestionFollow.question_id).where(
        QuestionFollow.user_id == user_id, QuestionFollow.question_id.in_(ids))))


def _group_label(db: Session, v: Viewer, q: Question) -> dict[str, Any] | None:
    if q.audience != "group" or not v.in_group(q.group_id):
        return None
    from agora.core.models import Group

    g = db.get(Group, q.group_id)
    return {"id": q.group_id, "name": g.name if g else ""}


def _community(db: Session, v: Viewer, slug: str | None) -> dict[str, Any] | None:
    if not slug:
        return None
    if slug not in v.community_names:
        v.load_communities([slug])
    return {"slug": slug, "name": v.community_names[slug]}


def is_community_admin(db: Session, v: Viewer, slug: str | None) -> bool:
    return v.is_admin(slug)


def flair(db: Session, v: Viewer, author: dict[str, Any] | None) -> dict[str, Any] | None:
    """Rank flair from Radiants (reputation module), only for named authors. Missing module: no flair."""
    if not author or not author.get("user_id") or author.get("anonymous"):
        return author
    uid = author["user_id"]
    if uid not in v.flairs:
        try:
            from agora.modules.reputation import api as rep

            v.flairs[uid] = rep.flair_for(db, [uid], v.user_id).get(uid)  # type: ignore[attr-defined]
        except (ImportError, AttributeError):  # module absent or older API: show no flair rather than fail the page
            v.flairs[uid] = None
    if v.flairs[uid]:
        author["flair"] = v.flairs[uid]
    return author


def brief(db: Session, v: Viewer, q: Question, votes: dict[str, int], follows: set[str],
          saved: set[str] | None = None) -> dict[str, Any]:
    mine = q.author_id == v.user_id
    community = _community(db, v, q.community)
    return {
        "id": q.id, "title": q.title or "[deleted]", "excerpt": _excerpt(q.body), "has_code": has_code(q.body), "fields": list(q.fields or []),
        "community": community, "communities": [community] if community else [],
        "tags": list(q.tags or []), "audience": q.audience, "group": _group_label(db, v, q),
        "anonymous": bool(q.anonymous), "author": flair(db, v, author_card(db, v, q.author_id, q.anonymous)),
        "status": q.status, "answer_count": shadow.answer_count(v, q), "score": q.score,
        "answered": bool(q.accepted_post_id), "created_at": _iso(q.created_at),
        "last_activity_at": _iso(shadow.last_activity(v, q)), "edited_at": _iso(q.edited_at),
        "my_vote": votes.get(q.id, 0), "following": q.id in follows, "saved": q.id in (saved or set()), "mine": mine,
        "removed_reason": q.removed_reason if q.status == "removed" and (mine or v.is_admin(q.community)) else None,
    }


def _post(db: Session, v: Viewer, q: Question, p: QuestionPost, votes: dict[str, int], children: list[dict],
          writable: bool) -> dict[str, Any]:
    mine = p.author_id == v.user_id
    gone = p.status != "visible"
    # Community admins see what they removed (to restore it); staff removals stay hidden from them.
    shown = mine or (p.status == "removed" and p.removed_by == "community" and v.is_admin(q.community))
    # P2-10: for an anonymous post the flag never depends on its author; the contact rule is applied on submit by
    # shadowing the reply for that author instead (rules.py).
    can_reply = writable and not gone and (bool(p.anonymous) or v.may_reach(p.author_id))
    return {
        "id": p.id, "kind": p.kind, "parent_id": p.parent_id, "depth": p.depth,
        "body": "" if gone and not shown else p.body, "status": p.status,
        "author": None if gone and not shown else flair(db, v, author_card(db, v, p.author_id, p.anonymous)),
        "score": p.score, "my_vote": votes.get(p.id, 0), "accepted": q.accepted_post_id == p.id,
        "created_at": _iso(p.created_at), "edited_at": _iso(p.edited_at), "mine": mine,
        "removed_reason": p.removed_reason if shown and p.status == "removed" else None,
        "can": {"reply": can_reply, "edit": mine and p.status == "visible", "delete": mine and p.status != "deleted",
                "vote": not mine and not gone and q.status not in ("deleted", "removed"),
                "accept": q.author_id == v.user_id and p.kind == "answer" and p.parent_id is None and not gone,
                "moderate": p.status != "deleted" and p.removed_by != "staff" and is_community_admin(db, v, q.community)},
        "replies": children, "_ups": p.ups or 0, "_downs": p.downs or 0,
    }


def _ts(iso: str | None) -> float:
    return datetime.fromisoformat(iso).timestamp() if iso else 0.0


def _sort_key(sort: str):
    if sort == "top":
        return lambda a: (-a["score"], a["created_at"] or "")
    if sort == "new":
        return lambda a: -_ts(a["created_at"])
    if sort == "old":
        return lambda a: a["created_at"] or ""
    if sort == "controversial":
        return lambda a: (-ranking.controversial(a["_ups"], a["_downs"]), a["created_at"] or "")
    return lambda a: (-ranking.best(a["_ups"], a["_downs"]), a["created_at"] or "")


def _sort_tree(items: list[dict[str, Any]], sort: str, accepted_first: bool) -> list[dict[str, Any]]:
    key = _sort_key(sort)
    items.sort(key=(lambda a: (not a["accepted"], key(a))) if accepted_first else key)
    for it in items:
        it["replies"] = _sort_tree(it["replies"], sort, False)
        it.pop("_ups", None)
        it.pop("_downs", None)
    return items


def full(db: Session, v: Viewer, q: Question, sort: str = "best") -> dict[str, Any]:
    posts = list(db.scalars(select(QuestionPost).where(QuestionPost.question_id == q.id)
                            .order_by(QuestionPost.created_at, QuestionPost.id)))
    # Every writer's name, badge and standing at once: a long thread costs as many queries as a short one.
    v.prefetch({p.author_id for p in [q, *posts] if p.author_id and not p.anonymous}, cards=True)
    v.prefetch({p.author_id for p in [q, *posts] if p.author_id})
    v.prefetch_reach({p.author_id for p in [q, *posts] if p.author_id and not p.anonymous})
    votes = my_votes(db, v.user_id, [q.id, *[p.id for p in posts]])
    follows = following(db, v.user_id, [q.id])
    writable = q.status == "open" and (bool(q.anonymous) or v.may_reach(q.author_id))
    by_parent: dict[str | None, list[QuestionPost]] = {}
    for p in posts:
        by_parent.setdefault(p.parent_id, []).append(p)

    def subtree(p: QuestionPost) -> dict[str, Any] | None:
        kids = [k for k in (subtree(c) for c in by_parent.get(p.id, [])) if k is not None]
        if not v.sees_post(p, q.community):
            # A deleted post with visible replies stays as a "[deleted]" placeholder; anything else hides its subtree.
            # A post shadowed for this viewer hides its subtree whatever its status (review L1).
            if p.status == "deleted" and kids and not v.shadowed(p):
                return _post(db, v, q, p, votes, kids, writable)
            return None
        return _post(db, v, q, p, votes, kids, writable)

    top = [t for t in (subtree(p) for p in by_parent.get(None, [])) if t is not None]
    answers = _sort_tree([t for t in top if t["kind"] == "answer"], sort, accepted_first=True)
    replies = _sort_tree([t for t in top if t["kind"] == "reply"], sort, accepted_first=False)
    from .saves import saved_ids

    out = brief(db, v, q, votes, follows, saved_ids(db, v.user_id, [q.id]))
    mine = out["mine"]
    out.update({
        "body": q.body, "accepted_post_id": q.accepted_post_id, "answers": answers,
        "replies": replies, "comment_sort": sort,
        "reply_anonymous": anonymous_standing(db, q, v.user_id),  # the viewer's own; how a new post goes out unless told
        "can": {"answer": writable, "reply": writable, "edit": mine and q.status in ("open", "closed"),
                "close": mine and q.status in ("open", "closed"), "delete": mine and q.status != "deleted",
                "vote": not mine and q.status in ("open", "closed"), "accept": mine and q.status in ("open", "closed"),
                "follow": q.status in ("open", "closed"), "save": q.status in ("open", "closed"),
                "moderate": q.status != "deleted" and q.removed_by != "staff" and is_community_admin(db, v, q.community)},
    })
    return out
