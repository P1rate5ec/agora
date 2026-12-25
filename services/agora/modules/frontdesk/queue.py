"""The author's side: the waiting questions, answering, approving AI drafts, digests and stats."""
from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import embeddings, notify
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import notes
from . import service as svc
from .models import Desk, DeskNote, DeskQuestion
from .provenance import clean_marks, public_refs, written_by

QUEUE_STATES = ("escalated", "resolved", "answered", "dismissed", "hidden")
INSTANT_PER_HOUR = 6  # instant alerts per desk; the rest of a rush arrives as one digest (send_due_digests)
SETTLING = timedelta(minutes=10)  # a question this old and still unannounced was not left to its own request


def _snip(text: str, n: int = 140) -> str:
    return text if len(text) <= n else text[: n - 1] + "..."


def escalate(db: Session, desk: Desk, q: DeskQuestion, reason: str) -> None:
    """Leave the question with the author. The alert names the paper, never the question's words."""
    q.status, q.escalation_reason = "escalated", reason
    if desk.away or desk.digest != "instant" or not svc.allow(db, f"desk:{desk.id}", "frontdesk.alert", INSTANT_PER_HOUR, 3600):
        return
    _alert(db, desk, "A reader asked a question about your paper", {"question_id": q.id})
    q.notified_at = utcnow()


def _alert(db: Session, desk: Desk, title: str, data: dict[str, Any]) -> None:
    for uid in svc.staff_ids(db, desk):
        notify.notify(db, uid, "frontdesk.question", title, desk.title[:200], {"desk_id": desk.id, **data})


def flush_digest(db: Session, desk: Desk, asked_for: bool = False) -> int:
    """One notification covering every waiting question not yet announced. Skipped while away, unless someone at the
    desk asked for it."""
    if (desk.away and not asked_for) or desk.status != "active":
        return 0
    rows = list(db.scalars(select(DeskQuestion).where(
        DeskQuestion.desk_id == desk.id, DeskQuestion.status == "escalated", DeskQuestion.notified_at.is_(None))
        .with_for_update(skip_locked=True)))
    if not rows:
        return 0
    n = len(rows)
    _alert(db, desk, f"{n} reader question{'' if n == 1 else 's'} waiting at your desk", {"digest": True})
    desk.last_digest_at = now = utcnow()
    for r in rows:
        r.notified_at = now
    db.flush()
    return n


def _aware(t: datetime | None) -> datetime | None:
    return t.replace(tzinfo=UTC) if t is not None and t.tzinfo is None else t


def send_due_digests(db: Session, now: datetime | None = None) -> int:
    """Hourly job. Daily desks: at most one digest a day. Instant desks: whatever no alert has announced yet (a rush
    over the hourly alert limit, or a request that died before it could tell the author)."""
    from agora.jobs import each_item

    now = _aware(now) or utcnow()
    oldest = select(DeskQuestion.desk_id, func.min(DeskQuestion.created_at).label("at")).where(
        DeskQuestion.status == "escalated", DeskQuestion.notified_at.is_(None)).group_by(DeskQuestion.desk_id).subquery()
    due = db.execute(select(Desk, oldest.c.at).join(oldest, oldest.c.desk_id == Desk.id)
                     .where(Desk.status == "active", Desk.away.is_(False))).all()
    total = 0
    for desk, first in due:
        last = _aware(desk.last_digest_at)
        if desk.digest == "daily" and last is not None and last > now - timedelta(hours=23, minutes=30):
            continue
        if desk.digest == "instant" and _aware(first) > now - SETTLING:  # type: ignore[operator]
            continue
        with each_item(db, "front desk digest"):
            total += flush_digest(db, desk)
    return total


# ------------------------------------------------------------------ the queue
def staff_question_view(q: DeskQuestion) -> dict[str, Any]:
    """What the desk's staff see. Never who asked: only whether the reader has an account."""
    waiting = q.status == "escalated"
    return {"id": q.id, "text": q.text, "status": q.status, "answer": q.answer, "answered_by": q.answered_by,
            "draft_answer": q.draft_answer if waiting else "", "escalation_reason": q.escalation_reason,
            "sources": [{"ref": c.get("ref"), "title": c.get("title"), "quotable": bool(c.get("quotable"))} for c in q.citations or []],
            "ask_count": q.ask_count, "published": q.published, "ai_ok": q.ai_ok, "asker_is_member": q.asker_id is not None,
            "asker_ignored": q.asker_blocked,
            "created_at": q.created_at.isoformat() if q.created_at else None,
            "answered_at": q.answered_at.isoformat() if q.answered_at else None}


def list_questions(db: Session, desk: Desk, status: str | None, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    """Waiting questions oldest first (longest wait on top), everything else newest first."""
    stmt = select(DeskQuestion).where(DeskQuestion.desk_id == desk.id)
    if status:
        if status not in QUEUE_STATES:
            raise BadRequest(f"status must be one of {', '.join(QUEUE_STATES)}")
        stmt = stmt.where(DeskQuestion.status == status)
    when = DeskQuestion.created_at.asc() if status == "escalated" else DeskQuestion.created_at.desc()
    return [staff_question_view(q) for q in db.scalars(stmt.order_by(when, DeskQuestion.id).limit(limit).offset(offset))]


def get_question(db: Session, desk: Desk, qid: str, lock: bool = False) -> DeskQuestion:
    stmt = select(DeskQuestion).where(DeskQuestion.id == qid, DeskQuestion.desk_id == desk.id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    q = db.execute(stmt).scalar_one_or_none()
    if q is None:
        raise NotFound("question not found")
    return q


def _tell_asker(db: Session, desk: Desk, q: DeskQuestion, title: str) -> None:
    from agora.modules.moderation import api as mod
    if q.asker_id and mod.may_reach(db, desk.owner_id, q.asker_id):
        notify.notify(db, q.asker_id, "frontdesk.answer", title, desk.title[:200],
                      {"desk_id": desk.id, "question_id": q.id, "slug": desk.slug})


def author_answer(db: Session, desk: Desk, qid: str, user_id: str, text: str, save_as_note: bool = False,
                  note_title: str = "", quotable: bool = False, publish: bool = False, replace: bool = False,
                  from_draft: bool = False) -> dict[str, Any]:
    """Answer a waiting (or dismissed) question; with `replace`, correct an answer already given, the AI's too.
    `from_draft`: the text started from the AI's draft (or answer); the reader is told so (provenance.py)."""
    q = get_question(db, desk, qid, lock=True)
    done = q.status in ("answered", "resolved")
    if q.status == "hidden" or (done and not replace):
        raise Conflict("this question was already answered" if done else "a moderator hid this question")
    text = text.strip()
    if not text:
        raise BadRequest("answer is empty")
    svc.check(text, "answer")
    by = written_by(q, text, from_draft)
    if by != "author":  # its source marks came with the draft; the sources are not listed under an edited answer
        text = clean_marks(text, set()) or text
    q.answer, q.answered_by, q.status, q.draft_answer, q.citations = text[:4000], by, "resolved", "", []
    q.answered_at, q.answered_by_user = utcnow(), user_id
    q.published = publish or (done and q.published)
    _tell_asker(db, desk, q, "The author corrected an answer to your question" if done else "The author answered your question")
    note_id = save_note(db, desk, q, user_id, note_title, quotable).id if save_as_note else None
    db.flush()
    return {**staff_question_view(q), "note_id": note_id}


def approve(db: Session, desk: Desk, qid: str, user_id: str, publish: bool = False) -> dict[str, Any]:
    """Send the AI's draft as it stands. Approving one written from quotable sources alone counts towards the desk's
    `approve_first`; after that many the AI answers readers directly."""
    q = get_question(db, desk, qid, lock=True)
    if q.status != "escalated" or not q.draft_answer:
        raise Conflict("there is no draft waiting for approval")
    svc.check(q.draft_answer, "answer")
    q.answer = clean_marks(q.draft_answer, public_refs(q.citations))
    q.answered_by, q.status, q.draft_answer = "approved", "resolved", ""
    q.answered_at, q.answered_by_user, q.published = utcnow(), user_id, publish
    if q.escalation_reason == "needs_approval" and all(c.get("quotable") for c in q.citations or []):
        db.execute(select(Desk.id).where(Desk.id == desk.id).with_for_update())
        db.refresh(desk)
        desk.approved_count += 1
    _tell_asker(db, desk, q, "Your question has an answer")
    db.flush()
    return staff_question_view(q)


def save_note(db: Session, desk: Desk, q: DeskQuestion, user_id: str, title: str = "", quotable: bool = False) -> DeskNote:
    if q.status != "resolved":
        raise BadRequest("answer the question first")
    answer = q.answer if q.answered_by == "author" else clean_marks(q.answer, set())
    if old := db.scalar(select(DeskNote).where(DeskNote.desk_id == desk.id, DeskNote.source_question_id == q.id).limit(1)):
        return notes.edit_note(db, desk, old.id, title or old.title, f"Q: {q.text}\nA: {answer}", None, quotable)
    return notes.add_note(db, desk, user_id, title or _snip(q.text, 80), f"Q: {q.text}\nA: {answer}", "faq", quotable, q.id)


def set_published(db: Session, q: DeskQuestion, published: bool) -> None:
    if published and q.status not in ("answered", "resolved"):
        raise BadRequest("only answered questions can be published")
    q.published = published
    db.flush()


def dismiss(db: Session, q: DeskQuestion) -> None:
    if q.status != "escalated":
        raise BadRequest("only waiting questions can be dismissed")
    q.status = "dismissed"  # an AI draft stays with the row, so that an answer copied from it is still recognised
    db.flush()


def ignore_asker(db: Session, desk: Desk, q: DeskQuestion, ignore: bool) -> None:
    """Take no more questions from whoever asked this one, without learning who it is. Waiting ones are dismissed."""
    if q.asker_id is None:
        raise BadRequest("this reader has no account; you can stop taking questions from visitors in the desk's settings")
    for r in db.scalars(select(DeskQuestion).where(DeskQuestion.desk_id == desk.id, DeskQuestion.asker_id == q.asker_id)):
        r.asker_blocked = ignore
        if ignore and r.status == "escalated":
            r.status = "dismissed"
    db.flush()


_STOP = {"what", "which", "does", "did", "how", "can", "could", "would", "you", "your", "the", "paper", "used", "about", "there"}


def stats(db: Session, desk: Desk) -> dict[str, Any]:
    """Counts for the desk's staff."""
    def n(*where: Any) -> int:
        return db.scalar(select(func.count()).select_from(DeskQuestion).where(DeskQuestion.desk_id == desk.id, *where)) or 0

    waiting = db.scalars(select(DeskQuestion.text).where(
        DeskQuestion.desk_id == desk.id, (DeskQuestion.status.in_(("escalated", "dismissed"))) | (DeskQuestion.answered_by == "author"))
        .order_by(DeskQuestion.created_at.desc()).limit(500))
    words = Counter(w for t in waiting for w in set(embeddings.tokenize(t)) if w not in _STOP and not re.fullmatch(r"\d+", w))
    return {
        "asked": n(), "answered_by_desk": n(DeskQuestion.answered_by == "desk"), "approved": n(DeskQuestion.answered_by.in_(("approved", "assisted"))),
        "escalated": n(DeskQuestion.escalation_reason != ""), "waiting_for_author": n(DeskQuestion.status == "escalated"),
        "answered_by_author": n(DeskQuestion.answered_by == "author"), "published": n(DeskQuestion.published.is_(True)),
        "top_unanswered_themes": [{"term": w, "count": c} for w, c in words.most_common(8)],
    }
