"""Questions: ask, answer, reply, vote, accept, follow. Services flush, never commit. Read rules live in rules.py,
JSON shapes in views.py, notifications in notices.py."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.ids import utcnow

from . import notices, ranking
from .models import Question, QuestionFollow, QuestionPost, QuestionVote
from .rules import Viewer, may_reach

AUDIENCES = ("members", "connections", "group")
MAX_DEPTH = 8  # Reddit-style deep threads; a reply to a depth-8 post attaches next to it (the app shows "continue thread")
LIMITS = {"ask": (10, 3600), "post": (60, 3600), "vote": (300, 3600), "edit": (60, 3600), "follow": (300, 3600), "join": (120, 3600),
          "community": (5, 7 * 86400), "admin": (300, 3600)}
_TAG = re.compile(r"[^a-z0-9+#.-]+")
_SPACE = re.compile(r"\s+")
CANT_WRITE = "you can't post in this thread"


# ---------------------------------------------------------------- input hygiene
def clean_fields(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for v in values or []:
        v = _SPACE.sub(" ", str(v)).strip()[:60]
        if v and v.lower() not in {o.lower() for o in out}:
            out.append(v)
    if len(out) > 3:
        raise BadRequest("at most 3 fields")
    return out


def clean_tags(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for v in values or []:
        t = _TAG.sub("-", str(v).strip().lower()).strip("-")[:32]
        if t and t not in out:
            out.append(t)
    if len(out) > 5:
        raise BadRequest("at most 5 tags")
    return out


def _check_text(*texts: str) -> None:
    from agora.modules.moderation.api import check_text

    for t in texts:
        if t:
            ok, reasons = check_text(t)
            if not ok:
                raise BadRequest("text not allowed: " + ", ".join(reasons))


def _rate(db: Session, user_id: str, action: str) -> None:
    from agora.modules.moderation.api import allow_action

    limit, per = LIMITS[action]
    if not allow_action(db, user_id, f"questions.{action}", limit, per):
        raise BadRequest("slow down: too many actions in a short time, try again later")


# ---------------------------------------------------------------- loading with the read rules
def visible_question(db: Session, v: Viewer, question_id: str) -> Question:
    q = db.get(Question, question_id)
    if q is None or not (v.sees_question(q) or is_tombstone_participant(db, v, q)):
        raise NotFound("question not found")
    return q


def is_tombstone_participant(db: Session, v: Viewer, q: Question) -> bool:
    """A question its author deleted stays open (as "[deleted]") to the people who wrote visible posts in it."""
    if q.status != "deleted":
        return False
    return db.scalar(select(func.count()).select_from(QuestionPost).where(
        QuestionPost.question_id == q.id, QuestionPost.author_id == v.user_id, QuestionPost.status == "visible")) > 0


def visible_post(db: Session, v: Viewer, post_id: str) -> tuple[Question, QuestionPost]:
    p = db.get(QuestionPost, post_id)
    if p is None:
        raise NotFound("post not found")
    q = visible_question(db, v, p.question_id)
    chain = p
    while chain is not None:  # the post and every post above it must be visible (a hidden parent hides its subtree)
        if not v.sees_post(chain, q.community):
            raise NotFound("post not found")
        chain = db.get(QuestionPost, chain.parent_id) if chain.parent_id else None
    return q, p


# ---------------------------------------------------------------- questions
def ask(db: Session, user_id: str, title: str, body: str, fields: list[str], tags: list[str], audience: str,
        group_id: str | None, anonymous: bool, community: str | None = None) -> Question:
    title, body = _SPACE.sub(" ", title).strip(), body.strip()
    if len(title) < 10:
        raise BadRequest("the question needs a title of at least 10 characters")
    if audience not in AUDIENCES:
        raise BadRequest(f"audience must be one of {', '.join(AUDIENCES)}")
    if audience == "group":
        from agora.core import groups

        if not group_id or not groups.is_member(db, group_id, user_id):
            raise NotFound("group not found")
    else:
        group_id = None
    if community:
        from . import communities

        c = communities.get(db, community)
        if c is None or c.status != "approved":
            raise NotFound("community not found")
        if communities.is_banned(db, c.slug, user_id):
            raise Forbidden(f"you are banned from posting in a/{c.slug}")
        community = c.slug
    _check_text(title, body)
    _rate(db, user_id, "ask")
    now = utcnow()
    q = Question(author_id=user_id, title=title, body=body, fields=clean_fields(fields), tags=clean_tags(tags),
                 audience=audience, group_id=group_id, community=community or None, anonymous=anonymous, last_activity_at=now, created_at=now,
                 hot=ranking.hot(0, now))
    db.add(q)
    db.flush()
    db.add(QuestionFollow(question_id=q.id, user_id=user_id))
    db.flush()
    return q


def _own_question(db: Session, user_id: str, question_id: str) -> Question:
    q = db.get(Question, question_id)
    if q is None or q.author_id != user_id or q.status == "deleted":
        raise NotFound("question not found")
    return q


def edit_question(db: Session, user_id: str, question_id: str, title: str | None, body: str | None,
                  fields: list[str] | None, tags: list[str] | None) -> Question:
    """Audience and anonymity never change after asking: answers were written for that audience."""
    q = _own_question(db, user_id, question_id)
    if q.status == "removed":
        raise Forbidden("moderators removed this question")
    if title is not None:
        title = _SPACE.sub(" ", title).strip()
        if len(title) < 10:
            raise BadRequest("the question needs a title of at least 10 characters")
    _check_text(title or "", body or "")
    _rate(db, user_id, "edit")
    if title is not None:
        q.title = title
    if body is not None:
        q.body = body.strip()
    if fields is not None:
        q.fields = clean_fields(fields)
    if tags is not None:
        q.tags = clean_tags(tags)
    q.edited_at = utcnow()
    db.flush()
    return q


def set_closed(db: Session, user_id: str, question_id: str, closed: bool) -> Question:
    q = _own_question(db, user_id, question_id)
    if q.status == "removed":
        raise Forbidden("moderators removed this question")
    q.status = "closed" if closed else "open"
    db.flush()
    return q


def delete_question(db: Session, user_id: str | None, question_id: str) -> None:
    """Author deletes (user_id given) or erasure (user_id None, called per question). Without answers the row and
    everything about it goes; with answers a "[deleted]" tombstone keeps other people's answers reachable to them."""
    q = db.get(Question, question_id) if user_id is None else _own_question(db, user_id, question_id)
    if q is None:
        return
    others = db.scalar(select(func.count()).select_from(QuestionPost).where(
        QuestionPost.question_id == q.id, QuestionPost.status == "visible",
        QuestionPost.author_id.is_not(None), QuestionPost.author_id != q.author_id)) or 0
    if others == 0:
        post_ids = list(db.scalars(select(QuestionPost.id).where(QuestionPost.question_id == q.id)))
        db.execute(delete(QuestionVote).where(QuestionVote.target_id.in_([q.id, *post_ids])))
        db.execute(delete(QuestionFollow).where(QuestionFollow.question_id == q.id))
        db.execute(delete(QuestionPost).where(QuestionPost.question_id == q.id))
        db.delete(q)
    else:
        q.status, q.title, q.body, q.fields, q.tags = "deleted", "", "", [], []
        q.accepted_post_id = None
        if user_id is None:
            q.author_id = None
    db.flush()


# ---------------------------------------------------------------- answers and replies
def _thread_authors(db: Session, q: Question, parent: QuestionPost | None) -> list[str | None]:
    return [q.author_id, parent.author_id if parent else None]


def write_post(db: Session, user_id: str, question_id: str, body: str, parent_id: str | None, kind: str,
               anonymous: bool) -> QuestionPost:
    v = Viewer.load(db, user_id)
    q = visible_question(db, v, question_id)
    if q.status != "open":
        raise Forbidden("this question is closed to new answers" if q.status == "closed" else CANT_WRITE)
    parent: QuestionPost | None = None
    if parent_id:
        q2, parent = visible_post(db, v, parent_id)
        if q2.id != q.id:
            raise NotFound("post not found")
        kind = "reply"
        if parent.depth >= MAX_DEPTH and parent.parent_id:
            parent = db.get(QuestionPost, parent.parent_id)
    elif kind not in ("answer", "reply"):
        raise BadRequest("kind must be answer or reply")
    _not_banned(db, q, user_id)
    # Answers and replies notify the question's author and the parent's author: that is contact (teen rule, blocks).
    if not all(may_reach(db, user_id, a) for a in _thread_authors(db, q, parent)):
        raise Forbidden(CANT_WRITE)
    body = body.strip()
    if not body:
        raise BadRequest("write something first")
    if kind == "reply" and len(body) > 2000:
        raise BadRequest("replies are at most 2000 characters; post a full answer instead")
    _check_text(body)
    _rate(db, user_id, "post")
    p = QuestionPost(question_id=q.id, author_id=user_id, kind=kind, body=body, anonymous=anonymous,
                     parent_id=parent.id if parent else None, depth=(parent.depth + 1) if parent else 0)
    db.add(p)
    if kind == "answer":
        q.answer_count = (q.answer_count or 0) + 1
    q.last_activity_at = utcnow()
    db.flush()
    notices.on_post(db, q, p, parent)
    return p


def _own_post(db: Session, user_id: str, post_id: str) -> QuestionPost:
    p = db.get(QuestionPost, post_id)
    if p is None or p.author_id != user_id or p.status == "deleted":
        raise NotFound("post not found")
    return p


def edit_post(db: Session, user_id: str, post_id: str, body: str) -> QuestionPost:
    p = _own_post(db, user_id, post_id)
    if p.status == "removed":
        raise Forbidden("moderators removed this post")
    body = body.strip()
    if not body:
        raise BadRequest("write something first")
    if p.kind == "reply" and len(body) > 2000:
        raise BadRequest("replies are at most 2000 characters")
    _check_text(body)
    _rate(db, user_id, "edit")
    p.body, p.edited_at = body, utcnow()
    db.flush()
    return p


def delete_post(db: Session, user_id: str | None, post_id: str) -> None:
    """The text goes at once; the row stays as "[deleted]" so replies under it keep their place."""
    p = db.get(QuestionPost, post_id) if user_id is None else _own_post(db, user_id, post_id)
    if p is None:
        return
    q = db.get(Question, p.question_id)
    if p.status == "visible" and p.kind == "answer" and q is not None:
        q.answer_count = max(0, (q.answer_count or 0) - 1)
    if q is not None and q.accepted_post_id == p.id:
        q.accepted_post_id = None
    p.status, p.body = "deleted", ""
    if user_id is None:
        p.author_id = None
    db.execute(delete(QuestionVote).where(QuestionVote.target_id == p.id))
    p.score = p.ups = p.downs = 0
    db.flush()


# ---------------------------------------------------------------- votes, accept, follow
def rescore(db: Session, target_kind: str, target_id: str) -> int:
    db.flush()
    rows = dict(db.execute(select(QuestionVote.value, func.count()).where(QuestionVote.target_id == target_id)
                           .group_by(QuestionVote.value)).all())
    ups, downs = int(rows.get(1, 0)), int(rows.get(-1, 0))
    row = db.get(Question if target_kind == "question" else QuestionPost, target_id)
    if row is not None:
        row.ups, row.downs, row.score = ups, downs, ups - downs
        if isinstance(row, Question):
            row.hot = ranking.hot(row.score, row.created_at)
    return ups - downs


def vote(db: Session, user_id: str, target_kind: str, target_id: str, value: int) -> dict[str, Any]:
    if value not in (-1, 0, 1):
        raise BadRequest("value must be -1, 0 or 1")
    v = Viewer.load(db, user_id)
    if target_kind == "question":
        target = visible_question(db, v, target_id)
        if target.status in ("deleted", "removed"):
            raise NotFound("question not found")
    elif target_kind == "post":
        _, target = visible_post(db, v, target_id)
    else:
        raise BadRequest("target must be question or post")
    if target.author_id == user_id:
        raise Forbidden("you can't vote on your own post")
    question = target if isinstance(target, Question) else db.get(Question, target.question_id)
    assert question is not None
    _not_banned(db, question, user_id)
    _rate(db, user_id, "vote")
    row = db.scalar(select(QuestionVote).where(QuestionVote.target_id == target_id, QuestionVote.user_id == user_id))
    previous = row.value if row is not None else 0
    if value == 0:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(QuestionVote(target_kind=target_kind, target_id=target_id, user_id=user_id, value=value))
    else:
        row.value = value
    db.flush()
    score = rescore(db, target_kind, target_id)
    if previous != value:
        # Radiants (Agora's karma, reputation module) subscribes. An anonymous writer's id never goes into the event.
        events.publish(db, "questions.vote_changed", {
            "target_kind": target_kind, "target_id": target_id, "question_id": question.id,
            "author_id": None if target.anonymous else target.author_id, "voter_id": user_id, "value": value,
            "previous": previous, "anonymous": bool(target.anonymous), "group_id": question.group_id,
            "community": question.community})
    return {"target_id": target_id, "score": score, "my_vote": value}


def _not_banned(db: Session, q: Question, user_id: str) -> None:
    if q.community:
        from . import communities

        if communities.is_banned(db, q.community, user_id):
            raise Forbidden(f"you are banned from posting in a/{q.community}")


def accept(db: Session, user_id: str, question_id: str, post_id: str | None) -> Question:
    q = _own_question(db, user_id, question_id)
    if q.status == "removed":
        raise Forbidden("moderators removed this question")
    if post_id is None:
        q.accepted_post_id = None
        db.flush()
        return q
    v = Viewer.load(db, user_id)
    q2, p = visible_post(db, v, post_id)
    if q2.id != q.id or p.kind != "answer" or p.parent_id is not None:
        raise BadRequest("only an answer to this question can be accepted")
    changed = q.accepted_post_id != p.id
    q.accepted_post_id, q.last_activity_at = p.id, utcnow()
    db.flush()
    if changed:
        notices.on_accept(db, q, p)
    return q


def follow(db: Session, user_id: str, question_id: str, on: bool) -> bool:
    v = Viewer.load(db, user_id)
    q = visible_question(db, v, question_id)
    _rate(db, user_id, "follow")
    row = db.scalar(select(QuestionFollow).where(QuestionFollow.question_id == q.id, QuestionFollow.user_id == user_id))
    if on and row is None:
        db.add(QuestionFollow(question_id=q.id, user_id=user_id))
    elif not on and row is not None:
        db.delete(row)
    db.flush()
    return on


# ---------------------------------------------------------------- staff (legal floor only)
def staff_set_removed(db: Session, kind: str, target_id: str, removed: bool, reason: str) -> dict[str, Any]:
    """Moderators remove content that crosses the legal floor or Agora's one rule (direct incitement to violence).
    Removal hides it from everyone but its author, who sees the reason. Restore undoes it."""
    return set_removed(db, kind, target_id, removed, reason, "staff")


def set_removed(db: Session, kind: str, target_id: str, removed: bool, reason: str, by: str) -> dict[str, Any]:
    """Remove (by staff or a community's admins) or restore. Publishes questions.status_changed for Radiants."""
    row = db.get(Question if kind == "question" else QuestionPost, target_id)
    if row is None or row.status == "deleted":
        raise NotFound("not found")
    row.removed_by = by if removed else ""
    if kind == "question":
        row.status, row.removed_reason = ("removed", reason[:200]) if removed else ("open", "")
    else:
        q = db.get(Question, row.question_id)
        was_visible = row.status == "visible"
        row.status, row.removed_reason = ("removed", reason[:200]) if removed else ("visible", "")
        if q is not None and row.kind == "answer" and was_visible != (row.status == "visible"):
            q.answer_count = max(0, (q.answer_count or 0) + (1 if row.status == "visible" else -1))
        if q is not None and removed and q.accepted_post_id == row.id:
            q.accepted_post_id = None
    db.flush()
    events.publish(db, "questions.status_changed", {"target_kind": "question" if kind == "question" else "post",
                                                    "target_id": target_id, "status": "removed" if removed else "visible",
                                                    "removed_by": by})
    return {"id": target_id, "kind": kind, "status": row.status, "author_id": row.author_id}


def staff_view(db: Session, kind: str, target_id: str) -> dict[str, Any]:
    row = db.get(Question if kind == "question" else QuestionPost, target_id)
    if row is None:
        raise NotFound("not found")
    out: dict[str, Any] = {"id": row.id, "kind": kind, "status": row.status, "author_id": row.author_id,
                           "anonymous": row.anonymous, "body": row.body, "removed_reason": row.removed_reason,
                           "created_at": row.created_at.isoformat() if row.created_at else None}
    if isinstance(row, Question):
        out.update({"title": row.title, "audience": row.audience, "group_id": row.group_id})
    else:
        out.update({"question_id": row.question_id, "parent_id": row.parent_id})
    return out
