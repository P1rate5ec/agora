"""Lists, search and "similar questions" for Questions. Rows are read in batches and filtered by rules.py for the
viewer, so nothing a viewer may not see is ever counted, ranked or returned. Plain word matching only: question text
is never sent to an AI model or embedded (no content is used for AI unless the member opts in)."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound

from . import views
from .models import Question, QuestionFollow
from .rules import Viewer

SCOPES = ("all", "my_fields", "following", "mine", "group")
SORTS = ("active", "new", "top", "unanswered")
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


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _profile_fields(db: Session, user_id: str) -> set[str]:
    from agora.modules.profile import api as prof

    p = prof.get_profile(db, user_id) or {}
    return {str(f).strip().lower() for f in p.get("fields") or [] if str(f).strip()}


def _scan(db: Session, stmt: Select) -> Iterator[Question]:
    offset = 0
    while offset < SCAN_CAP:
        rows = list(db.scalars(stmt.offset(offset).limit(BATCH)))
        yield from rows
        if len(rows) < BATCH:
            return
        offset += BATCH


def _base(db: Session, v: Viewer, scope: str, sort: str, group_id: str | None, text: str) -> Select:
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
    if scope == "group" or group_id:
        if not group_id or not v.in_group(group_id):
            raise NotFound("group not found")
        stmt = stmt.where(Question.audience == "group", Question.group_id == group_id)
    for w in words(text):
        pat = _like(w)
        stmt = stmt.where(or_(func.lower(Question.title).like(pat, escape="\\"),
                              func.lower(Question.body).like(pat, escape="\\")))
    if sort == "unanswered":
        stmt = stmt.where(Question.answer_count == 0)
    order = {"active": (Question.last_activity_at.desc(),), "new": (Question.created_at.desc(),),
             "top": (Question.score.desc(), Question.last_activity_at.desc()),
             "unanswered": (Question.created_at.desc(),)}[sort]
    return stmt.order_by(*order, Question.id)


def list_questions(db: Session, user_id: str, scope: str = "all", sort: str = "active", field: str = "",
                   tag: str = "", text: str = "", group_id: str | None = None, cursor: int = 0,
                   limit: int = 20) -> dict[str, Any]:
    v = Viewer.load(db, user_id)
    stmt = _base(db, v, scope, sort, group_id, text)
    want_fields = _profile_fields(db, user_id) if scope == "my_fields" else set()
    if scope == "my_fields" and not want_fields:
        return {"items": [], "next_cursor": None, "needs_fields": True}
    field_l, tag_l = field.strip().lower(), tag.strip().lower()
    picked: list[Question] = []
    seen = 0
    for q in _scan(db, stmt):
        if not v.sees_question(q, for_list=True):
            continue
        qf = {str(f).lower() for f in q.fields or []}
        if want_fields and not (qf & want_fields):
            continue
        if field_l and field_l not in qf:
            continue
        if tag_l and tag_l not in (q.tags or []):
            continue
        seen += 1
        if seen <= cursor:
            continue
        picked.append(q)
        if len(picked) > limit:
            break
    more = len(picked) > limit
    picked = picked[:limit]
    ids = [q.id for q in picked]
    votes, follows = views.my_votes(db, user_id, ids), views.following(db, user_id, ids)
    return {"items": [views.brief(db, v, q, votes, follows) for q in picked],
            "next_cursor": cursor + limit if more else None}


def similar(db: Session, user_id: str, title: str, limit: int = 5) -> list[dict[str, Any]]:
    """Questions that share words with a draft title, so people find an existing thread before asking again."""
    terms = words(title)
    if not terms:
        return []
    v = Viewer.load(db, user_id)
    stmt = select(Question).where(Question.status.in_(("open", "closed")), or_(
        *[func.lower(Question.title).like(_like(w), escape="\\") for w in terms])).order_by(
        Question.last_activity_at.desc()).limit(400)
    scored: list[tuple[int, Question]] = []
    for q in db.scalars(stmt):
        if v.sees_question(q, for_list=True):
            overlap = len(set(words(q.title, 30)) & set(terms))
            if overlap >= min(2, len(terms)):
                scored.append((overlap, q))
    scored.sort(key=lambda s: (-s[0], -(s[1].score or 0)))
    return [{"id": q.id, "title": q.title, "answer_count": q.answer_count, "answered": bool(q.accepted_post_id)}
            for _, q in scored[:limit]]


def topics(db: Session, user_id: str) -> dict[str, Any]:
    """Filter chips: the viewer's own profile fields plus the most used fields and tags among questions they can see."""
    v = Viewer.load(db, user_id)
    fields_c: Counter[str] = Counter()
    tags_c: Counter[str] = Counter()
    stmt = select(Question).where(Question.status.in_(("open", "closed"))).order_by(Question.last_activity_at.desc())
    for i, q in enumerate(_scan(db, stmt)):
        if i >= 1000:
            break
        if v.sees_question(q, for_list=True):
            fields_c.update(q.fields or [])
            tags_c.update(q.tags or [])
    mine = sorted(_profile_fields(db, user_id))
    return {"my_fields": mine, "fields": [f for f, _ in fields_c.most_common(20)],
            "tags": [t for t, _ in tags_c.most_common(30)]}


def search(db: Session, user_id: str, text: str, limit: int = 5) -> list[dict[str, Any]]:
    """For the global search box (search module)."""
    terms = words(text)
    if not terms:
        return []
    page = list_questions(db, user_id, scope="all", sort="top", text=text, limit=limit)

    def score(title: str) -> float:  # 0.5 to 0.85: share of the query's words found in the title (body hits count less)
        return round(0.5 + 0.35 * len(set(words(title, 30)) & set(terms)) / len(terms), 3)

    return [{"type": "questions", "id": q["id"], "title": q["title"], "snippet": q["excerpt"],
             "url": f"/questions/{q['id']}", "score": score(q["title"]), "answer_count": q["answer_count"],
             "answered": q["answered"]} for q in page["items"]]
