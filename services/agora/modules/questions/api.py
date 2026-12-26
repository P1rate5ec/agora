"""Functions other modules may call (Questions is a core module, so these are always available)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest

from . import listing
from . import service as svc
from .models import (
    Question,
    QuestionCommunity,
    QuestionCommunityBan,
    QuestionCommunityBanHandle,
    QuestionCommunityJoin,
    QuestionCommunityRole,
    QuestionFollow,
    QuestionPost,
    QuestionSave,
    QuestionVote,
)


def search_questions(db: Session, viewer_id: str, text: str, limit: int = 5) -> list[dict[str, Any]]:
    """Questions the viewer may see that match every word of `text` (title or body). For the global search box:
    [{type: "questions", id, title, snippet, url, score, answer_count, answered}]."""
    return listing.search(db, viewer_id, text, limit)


def communities_of(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Approved communities a member joined: [{slug, name, fields}]. A discovery signal for matching ("people in
    the same communities"). Membership is private, so callers may use it to rank or explain a match to the member
    themselves, never to list who joined a community."""
    rows = db.scalars(select(QuestionCommunity).join(
        QuestionCommunityJoin, QuestionCommunityJoin.slug == QuestionCommunity.slug).where(
        QuestionCommunityJoin.user_id == user_id, QuestionCommunity.status == "approved").order_by(QuestionCommunity.slug))
    return [{"slug": c.slug, "name": c.name, "fields": list(c.fields or [])} for c in rows]


def list_communities(db: Session, viewer_id: str) -> list[dict[str, Any]]:
    """Approved communities a member can ask in, their own first, then by size: [{slug, name, description, fields,
    joined}]. Who else joined is never included."""
    from .communities import joined

    mine = joined(db, viewer_id)
    rows = list(db.scalars(select(QuestionCommunity).where(QuestionCommunity.status == "approved").order_by(
        QuestionCommunity.member_count.desc(), QuestionCommunity.slug).limit(200)))
    rows.sort(key=lambda c: c.slug not in mine)
    return [{"slug": c.slug, "name": c.name, "description": c.description, "fields": list(c.fields or []),
             "joined": c.slug in mine} for c in rows]


def read_question(db: Session, viewer_id: str, question_id: str) -> dict[str, Any]:
    """One question and its answers as `viewer_id` may see them (NotFound otherwise): {id, title, body, status,
    audience, anonymous, author_id, answer_count, answered, created_at, answers: [{id, body, anonymous, author_id,
    score, accepted, created_at}]}. An unsigned question or answer has author_id None, even the viewer's own, so
    callers can never pass on who wrote it."""
    from . import views
    from .rules import Viewer

    v = Viewer.load(db, viewer_id)
    q = views.full(db, v, svc.visible_question(db, v, question_id))
    ids = [a["id"] for a in q["answers"] if a["status"] == "visible"]
    rows = {p.id: p for p in db.scalars(select(QuestionPost).where(QuestionPost.id.in_(ids)))} if ids else {}
    row = db.get(Question, question_id)
    assert row is not None
    return {"id": q["id"], "title": q["title"], "body": q["body"], "status": q["status"], "audience": q["audience"],
            "anonymous": q["anonymous"], "author_id": None if q["anonymous"] else row.author_id,
            "answer_count": q["answer_count"], "answered": q["answered"], "created_at": q["created_at"],
            "answers": [{"id": a["id"], "body": a["body"], "anonymous": bool(rows[a["id"]].anonymous),
                         "author_id": None if rows[a["id"]].anonymous else rows[a["id"]].author_id, "score": a["score"],
                         "accepted": a["accepted"], "created_at": a["created_at"]} for a in q["answers"] if a["id"] in rows]}


def ask(db: Session, user_id: str, title: str, body: str, community: str | None = None) -> str:
    """Ask all members, under the member's own name, on behalf of a human. Callers (byoagent drafts) must have the
    human's approval; every check of the ask form applies. Returns the question id."""
    if len(title) > 200 or len(body) > 10_000:
        raise BadRequest("a question has at most 200 characters in its title and 10,000 in its details")
    return svc.ask(db, user_id, title, body, [], [], "members", None, False, community).id


def answer(db: Session, user_id: str, question_id: str, body: str) -> str:
    """Answer under the member's own name, on behalf of a human who approved it. Every check applies. Returns the id."""
    if len(body) > 10_000:
        raise BadRequest("an answer has at most 10,000 characters")
    return svc.write_post(db, user_id, question_id, body, None, "answer", False).id


def author_of(db: Session, kind: str, target_id: str) -> str | None:
    """Who a report is about (moderation binds report targets on the server). kind: question | question_post."""
    row = db.get(Question if kind == "question" else QuestionPost, target_id)
    return row.author_id if row is not None else None


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """Everything this member wrote here, with anonymity flags, plus their own votes, follows and saves."""
    qs = db.scalars(select(Question).where(Question.author_id == user_id).order_by(Question.created_at))
    ps = db.scalars(select(QuestionPost).where(QuestionPost.author_id == user_id).order_by(QuestionPost.created_at))
    votes = db.scalars(select(QuestionVote).where(QuestionVote.user_id == user_id))
    follows = db.scalars(select(QuestionFollow.question_id).where(QuestionFollow.user_id == user_id))
    return {
        "questions": [{"id": q.id, "title": q.title, "body": q.body, "fields": q.fields, "tags": q.tags,
                       "audience": q.audience, "group_id": q.group_id, "anonymous": q.anonymous, "status": q.status,
                       "created_at": q.created_at.isoformat() if q.created_at else None} for q in qs],
        "posts": [{"id": p.id, "question_id": p.question_id, "kind": p.kind, "parent_id": p.parent_id, "body": p.body,
                   "anonymous": p.anonymous, "status": p.status,
                   "created_at": p.created_at.isoformat() if p.created_at else None} for p in ps],
        "votes": [{"target_kind": v.target_kind, "target_id": v.target_id, "value": v.value} for v in votes],
        "following": list(follows),
        "saved": list(db.scalars(select(QuestionSave.question_id).where(QuestionSave.user_id == user_id))),
        "communities_joined": list(db.scalars(select(QuestionCommunityJoin.slug).where(
            QuestionCommunityJoin.user_id == user_id))),
        "community_roles": [{"slug": r.slug, "role": r.role} for r in db.scalars(
            select(QuestionCommunityRole).where(QuestionCommunityRole.user_id == user_id))],
        "communities_requested": [{"slug": c.slug, "name": c.name, "description": c.description, "rules": c.rules,
                                   "status": c.status} for c in db.scalars(
            select(QuestionCommunity).where(QuestionCommunity.created_by == user_id))],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    """Account erasure: votes and follows go; posts and questions lose their text and author. Threads that hold other
    people's answers stay as "[deleted]" so those answers survive."""
    touched: set[tuple[str, str]] = set()
    for v in list(db.scalars(select(QuestionVote).where(QuestionVote.user_id == user_id))):
        touched.add((v.target_kind, v.target_id))
        db.delete(v)
    for f in list(db.scalars(select(QuestionFollow).where(QuestionFollow.user_id == user_id))):
        db.delete(f)
    for s in list(db.scalars(select(QuestionSave).where(QuestionSave.user_id == user_id))):
        db.delete(s)
    _leave_communities(db, user_id)
    db.flush()
    for kind, tid in touched:
        svc.rescore(db, kind, tid)
    for pid in list(db.scalars(select(QuestionPost.id).where(QuestionPost.author_id == user_id))):
        svc.delete_post(db, None, pid)
    for qid in list(db.scalars(select(Question.id).where(Question.author_id == user_id))):
        svc.delete_question(db, None, qid)
    from .shadow import forget_user

    forget_user(db, user_id)
    db.flush()


def _leave_communities(db: Session, user_id: str) -> None:
    """Joins, admin roles and bans go; an owner's community passes to its longest-serving admin (or stays with
    staff when there is none); communities they requested no longer name them."""
    from . import communities as com

    for j in list(db.scalars(select(QuestionCommunityJoin).where(QuestionCommunityJoin.user_id == user_id))):
        db.delete(j)
        db.flush()
        c = com.get(db, j.slug)
        if c is not None:
            c.member_count = len(list(db.scalars(select(QuestionCommunityJoin.id).where(
                QuestionCommunityJoin.slug == c.slug))))
    for r in list(db.scalars(select(QuestionCommunityRole).where(QuestionCommunityRole.user_id == user_id))):
        if r.role == "owner":
            nxt = next((x for x in com.admins(db, r.slug) if x.user_id != user_id), None)
            if nxt is not None:
                nxt.role = "owner"
        db.delete(r)
    for b in list(db.scalars(select(QuestionCommunityBan).where(QuestionCommunityBan.user_id == user_id))):
        db.delete(b)
    for h in list(db.scalars(select(QuestionCommunityBanHandle).where(QuestionCommunityBanHandle.user_id == user_id))):
        db.delete(h)
    for h in db.scalars(select(QuestionCommunityBanHandle).where(QuestionCommunityBanHandle.banned_by == user_id)):
        h.banned_by = None
    for c in db.scalars(select(QuestionCommunity).where(QuestionCommunity.created_by == user_id)):
        c.created_by = None
    for b in db.scalars(select(QuestionCommunityBan).where(QuestionCommunityBan.banned_by == user_id)):
        b.banned_by = None
    for r in db.scalars(select(QuestionCommunityRole).where(QuestionCommunityRole.added_by == user_id)):
        r.added_by = None


def writing_times(db: Session) -> list[tuple[str, datetime]]:
    """(member id, when) for each question, answer or reply, for the anonymous launch totals (staffaudit/launch.py). No text, title or
    question id; the caller may only publish totals of five people or more, because anonymous posts are included."""
    out: list[tuple[str, datetime]] = []
    for model in (Question, QuestionPost):
        out += [(u, at) for u, at in db.execute(select(model.author_id, model.created_at).where(model.author_id.is_not(None)))]
    return out
