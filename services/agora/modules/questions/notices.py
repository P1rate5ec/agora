"""Notifications for Questions. A notification never names an anonymous writer, never quotes the post (push may be
shown on a lock screen) and only reaches people who can open what it points to under rules.py."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.notify import notify

from .models import Question, QuestionFollow, QuestionPost
from .rules import Viewer

MAX_TITLE = 80


def _title(q: Question) -> str:
    t = q.title or "a question"
    return t if len(t) <= MAX_TITLE else t[: MAX_TITLE - 1] + "…"


def _can_open(db: Session, user_id: str, q: Question, p: QuestionPost) -> bool:
    v = Viewer.load(db, user_id)
    if not v.sees_question(q) or not v.sees_post(p):
        return False
    parent = db.get(QuestionPost, p.parent_id) if p.parent_id else None
    while parent is not None:
        if not v.sees_post(parent):
            return False
        parent = db.get(QuestionPost, parent.parent_id) if parent.parent_id else None
    return True


def _send(db: Session, user_id: str | None, q: Question, p: QuestionPost, kind: str, title: str) -> None:
    if not user_id or user_id == p.author_id or not _can_open(db, user_id, q, p):
        return
    notify(db, user_id, kind, title, _title(q), {"question_id": q.id, "post_id": p.id, "url": f"/questions/{q.id}#p-{p.id}"})


def on_post(db: Session, q: Question, p: QuestionPost, parent: QuestionPost | None) -> None:
    told: set[str] = set()
    if parent is not None and parent.author_id:
        _send(db, parent.author_id, q, p, "questions.reply", "New reply to your post")
        told.add(parent.author_id)
    if p.kind == "reply" and parent is None and q.author_id:
        _send(db, q.author_id, q, p, "questions.reply", "New reply on your question")
        told.add(q.author_id)
    if p.kind != "answer":
        return
    for uid in db.scalars(select(QuestionFollow.user_id).where(QuestionFollow.question_id == q.id)):
        if uid in told:
            continue
        mine = uid == q.author_id
        _send(db, uid, q, p, "questions.answer", "New answer to your question" if mine else "New answer on a question you follow")


def on_accept(db: Session, q: Question, p: QuestionPost) -> None:
    if p.author_id and p.author_id != q.author_id and _can_open(db, p.author_id, q, p):
        notify(db, p.author_id, "questions.accepted", "Your answer was accepted", _title(q),
               {"question_id": q.id, "post_id": p.id, "url": f"/questions/{q.id}#p-{p.id}"})
