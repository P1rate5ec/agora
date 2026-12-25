"""Lists, search and "similar questions" for Questions. Rows are read in batches and filtered by rules.py for the
viewer, so nothing a viewer may not see is ever counted, ranked or returned. Plain word matching only: question text
is never sent to an AI model or embedded (no content is used for AI unless the member opts in)."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow

from . import communities as communities_mod
from . import ranking, shadow, views
from .models import Question, QuestionFollow, QuestionSave
from .rules import Viewer

# home = questions in communities the member joined, plus questions tagged with their profile fields (Reddit's Home);
# my_fields = old name of home
SCOPES = ("all", "home", "my_fields", "following", "saved", "mine", "group")
SORTS = ("hot", "new", "top", "active", "unanswered", "controversial")
WINDOWS = {"day": timedelta(days=1), "week": timedelta(days=7), "month": timedelta(days=30),
           "year": timedelta(days=365), "all": None}
BATCH = 200
SCAN_CAP = 3000  # rows read per request at most (launch scale); a later index can replace this
_WORD = re.compile(r"[\w+#.-]{2,}", re.UNICODE)
STOP = frozenset(["the", "and", "for", "with", "that", "this", "what", "how", "why", "who", "when", "where", "which", "does", "are", "can", "any", "is", "it", "of", "to", "in", "on", "a", "an", "do", "i", "we", "you", "be", "or", "there", "has", "have", "from", "about", "into", "your", "my", "our", "their"])


def words(text: str, limit: int = 8) -> list[str]:
    out: list[str] = []
    for w in _WORD.findall((text or "").lower()):
        w = w.strip(".-")
        if len(w) >= 2 and w not in STOP and w not in out:
            out.append(w)
    return out[:limit]


def stem(word: str) -> str:
    """A word without its common English ending, so "replicated" finds "replicating" and "studies" finds "study"."""
    for end, put in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", ""), ("e", "")):
        if word.endswith(end) and len(word) - len(end) >= 4 and not word.endswith("ss"):
            return word[: -len(end)] + put
    return word


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _profile_fields(db: Session, user_id: str) -> set[str]:
    """Community slugs of the member's own profile fields."""
    from agora.modules.profile import api as prof

    p = prof.get_profile(db, user_id) or {}
    return {s for s in (ranking.slug(str(f)) for f in p.get("fields") or []) if s}


def slugs_of(q: Question) -> set[str]:
    return {s for s in (ranking.slug(str(f)) for f in q.fields or []) if s}


def _scan(db: Session, stmt: Select, v: Viewer | None = None) -> Iterator[Question]:
    """Candidates in batches; with a viewer, each batch's authors are looked up at once (Viewer.prefetch)."""
    offset = 0
    while offset < SCAN_CAP:
        rows = list(db.scalars(stmt.offset(offset).limit(BATCH)))
        if v is not None:
            v.prefetch({q.author_id for q in rows if q.author_id and not q.anonymous})
        yield from rows
        if len(rows) < BATCH:
            return
        offset += BATCH


def _base(db: Session, v: Viewer, scope: str, sort: str, group_id: str | None, text: str, window: str) -> Select:
    if scope not in SCOPES:
        raise BadRequest(f"scope must be one of {', '.join(SCOPES)}")
    if sort not in SORTS:
        raise BadRequest(f"sort must be one of {', '.join(SORTS)}")
    stmt = select(Question)
    if scope == "mine":
        stmt = stmt.where(Question.author_id == v.user_id, Question.status.in_(("open", "closed", "removed")))
    else:
        stmt = stmt.where(Question.status.in_(("open", "closed")))
    if scope == "following":
        stmt = stmt.where(Question.id.in_(select(QuestionFollow.question_id).where(QuestionFollow.user_id == v.user_id)))
    if scope == "saved":  # the member's own saves; rules.py still filters what they may see now
        stmt = stmt.where(Question.id.in_(select(QuestionSave.question_id).where(QuestionSave.user_id == v.user_id)))
    if scope == "group" or group_id:
        if not group_id or not v.in_group(group_id):
            raise NotFound("group not found")
        stmt = stmt.where(Question.audience == "group", Question.group_id == group_id)
    for w in words(text):
        pat = _like(w)
        stmt = stmt.where(or_(func.lower(Question.title).like(pat, escape="\\"),
                              func.lower(Question.body).like(pat, escape="\\")))
    if window not in WINDOWS:
        raise BadRequest(f"t must be one of {', '.join(WINDOWS)}")
    if sort in ("top", "controversial") and WINDOWS[window] is not None:
        stmt = stmt.where(Question.created_at >= utcnow() - WINDOWS[window])
    if sort == "unanswered":  # global count; the viewer's own corrections are applied in list_questions
        affected = shadow.affected(v)
        stmt = stmt.where(or_(Question.answer_count == 0, Question.id.in_(affected)) if affected
                          else Question.answer_count == 0)
    if sort == "controversial":
        stmt = stmt.where(Question.ups > 0, Question.downs > 0)
    order = {"hot": (Question.hot.desc(),), "active": (Question.last_activity_at.desc(),),
             "new": (Question.created_at.desc(),), "top": (Question.score.desc(), Question.created_at.desc()),
             "unanswered": (Question.created_at.desc(),),
             "controversial": ((Question.ups + Question.downs).desc(), Question.created_at.desc())}[sort]
    return stmt.order_by(*order, Question.id)


def list_questions(db: Session, user_id: str, scope: str = "all", sort: str = "hot", field: str = "",
                   tag: str = "", text: str = "", group_id: str | None = None, cursor: int = 0,
                   limit: int = 20, window: str = "all", community: str = "") -> dict[str, Any]:
    v = Viewer.load(db, user_id)
    stmt = _base(db, v, scope, sort, group_id, text, window)
    if community:
        c = communities_mod.get(db, community)
        if c is None or not v.community_live(c.slug):
            raise NotFound("community not found")
        stmt = stmt.where(Question.community == c.slug)
    home = scope in ("home", "my_fields")
    joined = communities_mod.joined(db, user_id) if home else set()
    want_fields = _profile_fields(db, user_id) if home else set()
    if home and not (joined or want_fields):
        return {"items": [], "next_cursor": None, "needs_fields": True}
    field_l, tag_l = ranking.slug(field), tag.strip().lower()

    def matches() -> Iterator[Question]:
        for q in _scan(db, stmt, v):
            if not v.sees_question(q, for_list=True):
                continue
            qf = slugs_of(q)
            if home and not (q.community in joined or qf & want_fields):
                continue
            if field_l and field_l not in qf:
                continue
            if tag_l and tag_l not in (q.tags or []):
                continue
            if sort == "unanswered" and shadow.answer_count(v, q) != 0:
                continue
            yield q

    if sort == "controversial":  # needs every candidate's ratio, so it is ranked here rather than in SQL
        ranked = sorted(matches(), key=lambda q: -ranking.controversial(q.ups or 0, q.downs or 0))
        picked = ranked[cursor: cursor + limit + 1]
    elif sort == "active" and shadow.affected(v):
        # Review C1: this viewer has posts hidden from them, so their "last activity" differs from the global one on
        # those questions; rank by their own view (nobody else's order changes).
        ranked = sorted(matches(), key=lambda q: (-(shadow.last_activity(v, q) or q.created_at).timestamp(), q.id))
        picked = ranked[cursor: cursor + limit + 1]
    else:
        picked = []
        for i, q in enumerate(matches()):
            if i < cursor:
                continue
            picked.append(q)
            if len(picked) > limit:
                break
    more = len(picked) > limit
    picked = picked[:limit]
    ids = [q.id for q in picked]
    votes, follows = views.my_votes(db, user_id, ids), views.following(db, user_id, ids)
    from .saves import saved_ids

    saved = saved_ids(db, user_id, ids)
    v.prefetch({q.author_id for q in picked if q.author_id and not q.anonymous}, cards=True)
    return {"items": [views.brief(db, v, q, votes, follows, saved) for q in picked],
            "next_cursor": cursor + limit if more else None}


def similar(db: Session, user_id: str, title: str, limit: int = 5) -> list[dict[str, Any]]:
    """Questions that share words with a draft title, so people find an existing thread before asking again."""
    terms = list(dict.fromkeys(stem(w) for w in words(title)))
    if not terms:
        return []
    v = Viewer.load(db, user_id)
    stmt = select(Question).where(Question.status.in_(("open", "closed")), or_(
        *[func.lower(Question.title).like(_like(w.rstrip("y")), escape="\\") for w in terms])).order_by(
        Question.last_activity_at.desc()).limit(400)
    scored: list[tuple[int, Question]] = []
    for q in db.scalars(stmt):
        if v.sees_question(q, for_list=True):
            overlap = len({stem(w) for w in words(q.title, 30)} & set(terms))
            if overlap >= min(2, len(terms)):
                scored.append((overlap, q))
    scored.sort(key=lambda s: (-s[0], -(s[1].score or 0)))
    return [{"id": q.id, "title": q.title, "answer_count": shadow.answer_count(v, q), "answered": bool(q.accepted_post_id)}
            for _, q in scored[:limit]]


def communities(db: Session, user_id: str) -> dict[str, Any]:
    """Communities for the rail and the directory: the member's own (joined, admin of, or their requests still in
    review) first, then approved ones by member count, each with how many questions the member can see in it, and
    the profile fields that also feed Home. Who joined a community is never shown, only how many."""
    v = Viewer.load(db, user_id)
    counts: Counter[str] = Counter()
    tags_c: Counter[str] = Counter()
    stmt = select(Question).where(Question.status.in_(("open", "closed"))).order_by(Question.last_activity_at.desc())
    for i, q in enumerate(_scan(db, stmt)):
        if i >= 1000:
            break
        if v.sees_question(q, for_list=True):
            if q.community:
                counts[q.community] += 1
            tags_c.update(q.tags or [])
    joined = communities_mod.joined(db, user_id)
    from .models import QuestionCommunity, QuestionCommunityRole

    admin_of = set(db.scalars(select(QuestionCommunityRole.slug).where(QuestionCommunityRole.user_id == user_id)))
    mine_pending = list(db.scalars(select(QuestionCommunity).where(
        QuestionCommunity.created_by == user_id, QuestionCommunity.status.in_(("pending", "rejected")))))
    approved = list(db.scalars(select(QuestionCommunity).where(QuestionCommunity.status == "approved")
                               .order_by(QuestionCommunity.member_count.desc(), QuestionCommunity.slug).limit(500)))
    card = lambda c: communities_mod.card(db, c, user_id, joined, counts)
    home = [card(c) for c in approved if c.slug in joined or c.slug in admin_of] + [card(c) for c in mine_pending]
    popular = [card(c) for c in approved if c.slug not in joined and c.slug not in admin_of][:50]
    fields = [{"slug": s, "name": s.replace("-", " ").capitalize(), "from_profile": True}
              for s in sorted(_profile_fields(db, user_id))]
    return {"home": home, "popular": popular, "fields": fields, "tags": [t for t, _ in tags_c.most_common(30)]}


def topics(db: Session, user_id: str) -> dict[str, Any]:
    """Older shape kept for clients that still call it: {my_fields, fields, tags} (slugs)."""
    c = communities(db, user_id)
    return {"my_fields": [x["slug"] for x in c["fields"]], "fields": [x["slug"] for x in c["home"] + c["popular"]],
            "tags": c["tags"]}


def search(db: Session, user_id: str, text: str, limit: int = 5) -> list[dict[str, Any]]:
    """For the global search box (search module)."""
    terms = words(text)
    if not terms:
        return []
    page = list_questions(db, user_id, scope="all", sort="top", text=text, limit=limit)  # all-time top

    def score(title: str) -> float:  # 0.5 to 0.85: share of the query's words found in the title (body hits count less)
        return round(0.5 + 0.35 * len(set(words(title, 30)) & set(terms)) / len(terms), 3)

    return [{"type": "questions", "id": q["id"], "title": q["title"], "snippet": q["excerpt"],
             "url": f"/questions/{q['id']}", "score": score(q["title"]), "answer_count": q["answer_count"],
             "answered": q["answered"]} for q in page["items"]]
