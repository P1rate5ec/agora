"""The reader's side: invitations, the 60 seconds, the answers, declining and reporting. All times are the server's."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from .models import CRAssignment, CRReading, CRSubmission
from .readers import lock_sub, match_readers, max_opens, one_at_a_time, opened_count, shut

WINDOW_SECONDS = 60
ANSWER_DEADLINE_MINUTES = 30
INVITE_TTL_DAYS = 3
MAX_OPENS_PER_DAY = 5
QUESTIONS = ("about", "found", "matters", "confused")
QUESTION_TEXT = {"about": "What is this about?", "found": "What did they find?",
                 "matters": "Why does it matter?", "confused": "What confused you?"}
NOTICE = ("This is an unpublished abstract shared in confidence. Do not copy, share, screenshot or discuss it. "
          "You will see it once, for 60 seconds.")
REPORT_REASONS = ("spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other")


def aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _assignment(db: Session, assignment_id: str, user_id: str) -> CRAssignment:
    a = db.get(CRAssignment, assignment_id)
    if a is None or a.reader_id != user_id:
        raise NotFound("read not found")
    return a


def _move(db: Session, a: CRAssignment, old: str, **values: Any) -> bool:
    """Change the state only if it is still `old`: of two requests at once, one wins."""
    done = db.execute(update(CRAssignment).where(CRAssignment.id == a.id, CRAssignment.status == old).values(**values)
                      .execution_options(synchronize_session=False)).rowcount == 1
    db.refresh(a)
    return done


def _times(opened: datetime, now: datetime) -> dict[str, Any]:
    opens = aware(opened) + timedelta(seconds=WINDOW_SECONDS)
    deadline = aware(opened) + timedelta(minutes=ANSWER_DEADLINE_MINUTES)
    return {"window_seconds": WINDOW_SECONDS, "seconds_left": max(0, round((opens - now).total_seconds())),
            "answer_opens_at": opens.isoformat(), "answer_deadline": deadline.isoformat()}


def read_view(db: Session, a: CRAssignment, now: datetime) -> dict[str, Any]:
    """An opened read. The text is in it only while the 60 seconds run, so a reload does not cost the reader their
    read and never gives them more time."""
    assert a.opened_at is not None
    out = {"assignment_id": a.id, "status": a.status, "notice": NOTICE, "questions": QUESTION_TEXT, **_times(a.opened_at, now)}
    sub = db.get(CRSubmission, a.submission_id) if out["seconds_left"] > 0 else None
    return {**out, "title": sub.title if sub else "", "text": sub.abstract if sub else ""}


def _author_reachable(db: Session, author_id: str, reader_id: str) -> bool:
    """May this reader still read for this author? The contact rule, minus the reader's OWN block: the reader is not
    told whose text it is, and an invitation that vanished or failed once they block someone would tell them. Their
    block holds from the next pairing on (match_readers). The author's block does withdraw the invitation: the reader
    did nothing, so to them it looks like any other one that ended."""
    from agora.modules.moderation import api as mod

    return (mod.is_reachable(db, author_id) and mod.is_reachable(db, reader_id) and author_id not in mod.blocked_by(db, reader_id)
            and mod.teen_pair_allowed(db, author_id, reader_id))


def invitations(db: Session, user_id: str, now: datetime | None = None) -> list[dict[str, Any]]:
    from agora.modules.moderation import api as mod

    now = now or utcnow()
    rows = list(db.scalars(select(CRAssignment).join(CRSubmission, CRSubmission.id == CRAssignment.submission_id).where(
        CRAssignment.reader_id == user_id, (CRAssignment.status == "opened")
        | ((CRAssignment.status == "invited") & (CRSubmission.status == "open"))).order_by(CRAssignment.created_at, CRAssignment.id)))
    seen = mod.reachable_ids(db, {a.author_id for a in rows if a.author_id}) - mod.blocked_by(db, user_id)  # see _author_reachable
    out = []
    for a in rows:
        if a.author_id not in seen:
            continue
        if a.status == "opened" and a.opened_at is not None:  # the text itself comes only from GET /reads/{id}
            t = _times(a.opened_at, now)
            if aware(a.opened_at) + timedelta(minutes=ANSWER_DEADLINE_MINUTES) <= now:
                continue
            out.append({"assignment_id": a.id, "status": a.status, "notice": NOTICE, "questions": QUESTION_TEXT, **t})
        elif aware(a.created_at) + timedelta(days=INVITE_TTL_DAYS) > now:
            out.append({"assignment_id": a.id, "status": a.status, "notice": NOTICE, "window_seconds": WINDOW_SECONDS,
                        "expires_at": (aware(a.created_at) + timedelta(days=INVITE_TTL_DAYS)).isoformat()})
    return out


def opens_left(db: Session, user_id: str, now: datetime | None = None) -> int:
    used = db.scalar(select(func.count()).select_from(CRAssignment).where(
        CRAssignment.reader_id == user_id, CRAssignment.opened_at >= (now or utcnow()) - timedelta(days=1))) or 0
    return max(0, MAX_OPENS_PER_DAY - used)


def open_read(db: Session, assignment_id: str, user_id: str, ack: bool, now: datetime | None = None) -> dict[str, Any]:
    from fastapi import HTTPException

    now = now or utcnow()
    a = _assignment(db, assignment_id, user_id)
    if not ack:
        raise BadRequest("you must accept the confidentiality notice")
    if a.status != "invited":
        raise Conflict("this read was already opened or is over")
    one_at_a_time(db, f"reader:{user_id}")  # the daily limit counts this reader's opens over all submissions
    sub = lock_sub(db, a.submission_id)
    if sub is None or sub.status != "open" or not _author_reachable(db, sub.author_id, user_id):  # at the moment of contact
        raise NotFound("read not found")
    if opened_count(db, sub.id) >= max_opens(sub):
        raise NotFound("read not found")
    if now - aware(a.created_at) > timedelta(days=INVITE_TTL_DAYS):
        raise Conflict("this invitation expired")
    if opens_left(db, user_id, now) <= 0:
        raise HTTPException(429, "that is enough reading for today; please come back tomorrow")
    if not _move(db, a, "invited", status="opened", ack_confidentiality=True, opened_at=now):
        raise Conflict("this read was already opened")
    return read_view(db, a, now)


def current_read(db: Session, assignment_id: str, user_id: str, now: datetime | None = None) -> dict[str, Any]:
    """The read I opened, after a reload."""
    now = now or utcnow()
    a = _assignment(db, assignment_id, user_id)
    if a.status != "opened" or a.opened_at is None:
        raise NotFound("read not found")
    if now > aware(a.opened_at) + timedelta(minutes=ANSWER_DEADLINE_MINUTES):
        raise Conflict("the time to answer is over")
    return read_view(db, a, now)


def answer(db: Session, assignment_id: str, user_id: str, answers: dict[str, str], now: datetime | None = None,
           thanks_ok: bool = False) -> dict[str, Any]:
    now = now or utcnow()
    a = _assignment(db, assignment_id, user_id)
    if a.status == "answered":
        raise Conflict("already answered")
    if a.status != "opened" or a.opened_at is None:
        raise Conflict("open the read first")
    if now < aware(a.opened_at) + timedelta(seconds=WINDOW_SECONDS):
        raise Forbidden("the 60 seconds are not over yet")
    if now > aware(a.opened_at) + timedelta(minutes=ANSWER_DEADLINE_MINUTES):
        raise Conflict("the time to answer is over")
    clean = {}
    for q in QUESTIONS:
        v = (answers.get(q) or "").strip()
        if not 3 <= len(v) <= 2000:
            raise BadRequest(f"“{QUESTION_TEXT[q]}” needs 3 to 2000 characters")
        clean[q] = v
    from agora.modules.moderation import api as mod

    ok, _ = mod.check_text("\n".join(clean.values()))
    if not ok:
        raise BadRequest("your answers were not accepted by the content filter")
    sub = lock_sub(db, a.submission_id)
    if sub is None:
        raise NotFound("read not found")
    if not _move(db, a, "opened", status="answered", answered_at=now, thanks_ok=thanks_ok):
        raise Conflict("already answered")
    n = db.scalar(select(func.count()).select_from(CRReading).where(CRReading.submission_id == sub.id, CRReading.ai.is_(False))) or 0
    db.add(CRReading(submission_id=sub.id, assignment_id=a.id, label=f"Reader {n + 1}", understood=clean))
    db.flush()
    answered = db.scalar(select(func.count()).select_from(CRAssignment).where(
        CRAssignment.submission_id == sub.id, CRAssignment.status == "answered")) or 0
    if answered >= sub.readers_wanted:
        shut(db, sub)
    if mod.is_reachable(db, sub.author_id):  # names nobody, and depends on no block: a missing notice would be a hint
        notify(db, sub.author_id, "coldread.reading", "Someone read your abstract cold", "See what they took away.", {"submission_id": sub.id})
    return {"ok": True}


def decline(db: Session, assignment_id: str, user_id: str, never_again: bool = False) -> dict[str, Any]:
    """Say no to an invitation, or leave a read unfinished. Another reader is asked instead."""
    a = _assignment(db, assignment_id, user_id)
    lock_sub(db, a.submission_id)
    db.refresh(a)
    if a.status not in ("invited", "opened") or not _move(db, a, a.status, status="declined", avoid=never_again):
        raise Conflict("this read is already over")
    match_readers(db, a.submission_id)
    return {"ok": True}


def file_report(db: Session, by: str, target: str, reason: str, text: str, about: str | None) -> None:
    from fastapi import HTTPException

    from agora.modules.moderation import api as mod

    if not mod.allow_action(db, by, "coldread.report", 10, 86400):
        raise HTTPException(429, "too many reports today; please contact support")
    code = reason if reason in REPORT_REASONS else "other"
    mod.system_report(db, "other", target, code, text[:2000], target_user_id=about)


def report_abstract(db: Session, assignment_id: str, user_id: str, reason: str, details: str) -> dict[str, Any]:
    """The reader reports the abstract they opened: moderators get its text and its author; the pair never meets again."""
    a = _assignment(db, assignment_id, user_id)
    sub = lock_sub(db, a.submission_id)
    db.refresh(a)
    if a.opened_at is None or sub is None:
        raise NotFound("read not found")
    file_report(db, user_id, f"coldread:submission:{sub.id}", reason,
                f"Reported by its reader. {details[:400]}\nTitle: {sub.title}\n{sub.abstract[:1200]}", sub.author_id)
    if a.status == "opened":
        a.status = "declined"
    a.avoid = True
    db.flush()
    return {"reported": True}
