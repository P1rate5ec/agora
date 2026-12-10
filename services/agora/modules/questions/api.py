"""Functions other modules may call (Questions is a core module, so these are always available)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import listing
from . import service as svc
from .models import Question, QuestionFollow, QuestionPost, QuestionVote


def search_questions(db: Session, viewer_id: str, text: str, limit: int = 5) -> list[dict[str, Any]]:
    """Questions the viewer may see that match every word of `text` (title or body). For the global search box:
    [{type: "questions", id, title, snippet, url, score, answer_count, answered}]."""
    return listing.search(db, viewer_id, text, limit)


def author_of(db: Session, kind: str, target_id: str) -> str | None:
    """Who a report is about (moderation binds report targets on the server). kind: question | question_post."""
    row = db.get(Question if kind == "question" else QuestionPost, target_id)
    return row.author_id if row is not None else None


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """Everything this member wrote here, with anonymity flags, plus their own votes and follows."""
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
    db.flush()
    for kind, tid in touched:
        svc.rescore(db, kind, tid)
    for pid in list(db.scalars(select(QuestionPost.id).where(QuestionPost.author_id == user_id))):
        svc.delete_post(db, None, pid)
    for qid in list(db.scalars(select(Question.id).where(Question.author_id == user_id))):
        svc.delete_question(db, None, qid)
    db.flush()
