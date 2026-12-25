"""The private Q&A between one asker and one person who answers: ready-made questions, then (when that switch is on)
written messages. What the member writes is passed on later, in fixed rounds (timing.py)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, delete, or_, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import pool, service
from .asking import get_inquiry, is_running
from .models import Inquiry, Lab, Message, Thread
from .timing import aware, next_day, next_round

SCALE_QUESTIONS = ("mentoring", "hours", "authorship_fairness", "funding_stability")
JOIN_AGAIN = ("yes", "no", "unsure")
QUESTIONS = {
    "mentoring": "How good was the mentoring? (1 poor - 5 excellent)",
    "hours": "Were the expected hours sustainable? (1 no - 5 yes)",
    "authorship_fairness": "Was authorship decided fairly? (1 no - 5 yes)",
    "funding_stability": "Was funding stable? (1 no - 5 yes)",
    "would_join_again": "Would you join again? (yes / no / unsure)",
}
DISCLAIMER = ("Private conversation under one-off names. One person's experience, not a rating of the lab. "
              "Do not share names or details that identify anyone, and do not pass on what you read here.")
CHECKED = "Agora checked that this person worked with this lab"  # the same words for everyone, never how it was checked
_CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.\w|https?://|www\.|(?:\+?\d[\s().-]?){8,}|@\w{3,}", re.IGNORECASE)
MAX_MESSAGES = 60
KEEP_THREAD = timedelta(days=30)  # after it ended
KEEP_REPORTED = timedelta(days=180)


def forgotten(now: datetime) -> ColumnElement[bool]:
    """Conversations past their time. The hourly job erases them (cleanup.py); until it has, nobody is shown them."""
    old = or_(Thread.expires_at < now - KEEP_THREAD, (Thread.status == "closed") & (Thread.updated_at < now - KEEP_THREAD))
    return and_(old, Thread.reported_at.is_(None) | (Thread.reported_at < now - KEEP_REPORTED))


def kept(db: Session, *where: Any, lock: bool = False) -> list[Thread]:
    """The conversations that may still be shown. What a member took back is erased here when its time has come and the
    job has not run yet (it does not while the feature is switched off)."""
    q = select(Thread).where(~forgotten(utcnow()), *where)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    rows = list(db.execute(q).scalars())
    for t in rows:
        if t.closing_at is not None and aware(t.closing_at) <= utcnow():
            finish_leaving(db, t)
    return rows


def role_in(t: Thread, user_id: str) -> str:
    return "candidate" if user_id == t.candidate_id else "member"


def thread_for(db: Session, user_id: str, thread_id: str, lock: bool = False) -> tuple[Thread, str]:
    """The asker cannot tell a thread that is still held back from one that does not exist."""
    t = next(iter(kept(db, Thread.id == thread_id, lock=lock)), None)
    if t is None or not user_id or user_id not in (t.candidate_id, t.member_id) or (user_id == t.candidate_id and not t.released):
        raise NotFound(service.NOT_FOUND)
    return t, role_in(t, user_id)


def is_open(t: Thread, role: str = "candidate") -> bool:
    """For the member it is over as soon as they leave; for the asker a little later (member_left)."""
    return t.status == "open" and aware(t.expires_at) >= utcnow() and (role == "candidate" or t.closing_at is None)


def _day(dt: Any) -> str | None:
    return aware(dt).date().isoformat() if dt else None


def _moment(m: Message, passed_on: bool) -> datetime:
    """Where a message stands in the conversation. For the asker, a member's message stands where it was passed on:
    between two of the asker's own messages it would tell when it was written."""
    return aware(m.release_at if passed_on and m.release_at else m.created_at)


def _message_view(m: Message, me: str, roles: dict[str, str], candidate_pid: str) -> dict[str, Any]:
    mine = m.author_pid == me
    held = mine and me != candidate_pid and m.release_at is not None and aware(m.release_at) > utcnow()
    # The other side gets the day it was passed on, never when it was written.
    when = m.created_at if mine or m.author_pid == candidate_pid else m.release_at
    return {"id": m.id, "author": m.author_pid, "role": roles.get(m.author_pid, "unknown"), "mine": mine, "body": m.body,
            "day": _day(when), "waiting": held}


def thread_view(db: Session, user_id: str, thread_id: str) -> dict[str, Any]:
    t, role = thread_for(db, user_id, thread_id)
    inq = db.get(Inquiry, t.inquiry_id)
    lab = db.get(Lab, inq.lab_id) if inq else None
    candidate = role == "candidate"
    me = t.candidate_pid if candidate else t.member_pid
    other = ({"role": "member", "pen_name": t.member_persona.get("pen_name", ""), "verified": CHECKED} if candidate
             else {"role": "candidate", **t.candidate_persona})
    roles = {t.candidate_pid: "candidate", t.member_pid: "member"}
    seen = [m for m in db.execute(select(Message).where(Message.thread_id == t.id)).scalars() if m.author_pid == me or m.released]
    seen.sort(key=lambda m: (_moment(m, candidate and m.author_pid == t.member_pid), aware(m.created_at), m.id))
    answers = (t.answers if t.answers_released or not candidate else None) or None
    open_ = is_open(t, role)
    return {"id": t.id, "lab": service.lab_view(lab) if lab else None, "you": {"pid": me, "role": role}, "counterpart": other,
            "your_name": (t.candidate_persona if candidate else t.member_persona).get("pen_name", ""),
            "title": f"{other['pen_name']} · {lab.name if lab else ''}", "questions": QUESTIONS, "answers": answers,
            "answers_editable": not candidate and open_ and not t.answers_released,
            "answers_passed_on": None if candidate else (_day(t.answers_release_at) if t.answers else None),
            "taken_back": candidate and not t.member_id and t.closing_at is None,
            "free_text_open": bool(open_ and answers and t.answers_released and service.free_text_enabled()),
            "status": "open" if open_ else "closed", "ends_on": _day(t.expires_at), "disclaimer": DISCLAIMER,
            "messages": [_message_view(m, me, roles, t.candidate_pid) for m in seen]}


def my_threads(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Conversations where the member answers."""
    kept(db, Thread.member_id == user_id)
    rows = db.execute(select(Thread, Lab).join(Inquiry, Inquiry.id == Thread.inquiry_id).join(Lab, Lab.id == Inquiry.lab_id)
                      .where(Thread.member_id == user_id, ~forgotten(utcnow())).order_by(Thread.created_at.desc()).limit(50)).all()
    return [{"id": t.id, "lab_name": lab.name, "title": f"{t.candidate_persona.get('pen_name', '')} · {lab.name}",
             "status": "open" if is_open(t, "member") else "closed", "answered": bool(t.answers), "ends_on": _day(t.expires_at)}
            for t, lab in rows]


def inquiry_view(db: Session, user_id: str, inquiry_id: str) -> dict[str, Any]:
    inq = get_inquiry(db, user_id, inquiry_id)
    lab = db.get(Lab, inq.lab_id)
    threads = sorted(kept(db, Thread.inquiry_id == inq.id, Thread.released.is_(True)),
                     key=lambda t: t.member_pid)  # by random id, never by when they said yes
    return {"id": inq.id, "lab": service.lab_view(lab) if lab else None, "lab_name": lab.name if lab else "",
            "your_name": inq.alias, "status": "open" if is_running(inq) else "closed", "ends_on": _day(inq.expires_at),
            "threads": [{"id": t.id, "name": t.member_persona.get("pen_name", ""), "status": "open" if is_open(t) else "closed",
                         "answered": bool(t.answers) and t.answers_released} for t in threads]}


def my_inquiries(db: Session, user_id: str) -> list[dict[str, Any]]:
    ids = db.execute(select(Inquiry.id).where(Inquiry.candidate_id == user_id).order_by(Inquiry.created_at.desc()).limit(50)).scalars()
    return [inquiry_view(db, user_id, i) for i in ids.all()]


def submit_answers(db: Session, user_id: str, thread_id: str, answers: dict[str, Any]) -> None:
    """Any question may be left out. Can be changed until it is passed on, never afterwards."""
    t, role = thread_for(db, user_id, thread_id, lock=True)
    if role != "member":
        raise NotFound(service.NOT_FOUND)
    if not is_open(t, role):
        raise Conflict("This conversation has ended.")
    if t.answers_released:
        raise Conflict("Your answers have been passed on and can no longer be changed.")
    clean: dict[str, Any] = {}
    for q in SCALE_QUESTIONS:
        v = answers.get(q)
        if v is not None:
            if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5:
                raise BadRequest("Please rate from 1 to 5, or leave the question out.")
            clean[q] = v
    if answers.get("would_join_again") is not None:
        if answers["would_join_again"] not in JOIN_AGAIN:
            raise BadRequest("Please answer yes, no or unsure, or leave the question out.")
        clean["would_join_again"] = answers["would_join_again"]
    if not clean:
        raise BadRequest("Please answer at least one question.")
    t.answers = clean
    t.answers_release_at = max(next_round(utcnow()), aware(t.release_at) if t.release_at else utcnow())
    db.flush()


def post_message(db: Session, user_id: str, thread_id: str, body: str) -> dict[str, Any]:
    t, role = thread_for(db, user_id, thread_id, lock=True)
    if not service.free_text_enabled():
        raise Conflict("Written messages are not available yet. The ready-made questions are.")
    if not is_open(t, role):
        raise Conflict("This conversation has ended.")
    if not t.answers_released:
        raise Conflict("You can write once the ready-made questions have been answered and passed on.")
    body = (body or "").strip()
    if not body or len(body) > 4000:
        raise BadRequest("message must be 1 to 4000 characters")
    if _CONTACT.search(body):
        raise BadRequest("Please leave out e-mail addresses, links, phone numbers and @names: they can identify someone.")
    service.check_text(body, "The message")
    if len(db.execute(select(Message.id).where(Message.thread_id == t.id)).all()) >= MAX_MESSAGES:
        raise Conflict("This conversation has reached its limit.")
    if not service.rate_ok(db, user_id, "message", 30, 3600):
        raise Conflict("That was a lot of messages. Please wait a little.")
    now, candidate = utcnow(), role == "candidate"
    # Nothing reaches a member who left or whose account was stopped, and the asker is not told: a visible stop would
    # point at one person. Blocks change nothing here, for the same reason (pool.py).
    reaches = t.closing_at is None and pool.may_continue(db, t.candidate_id, t.member_id)
    m = Message(thread_id=t.id, author_pid=t.candidate_pid if candidate else t.member_pid, body=body, created_at=now,
                release_at=now if candidate else next_round(now), released=candidate and reaches)
    db.add(m)
    db.flush()
    if m.released:
        from .asking import tell

        tell(db, t.member_id)
    return {"id": m.id}


def end_thread(db: Session, user_id: str, thread_id: str, take_back: bool = False) -> None:
    """Either side can stop at any time. The person who answered can also take back everything they said."""
    t, role = thread_for(db, user_id, thread_id, lock=True)
    if role == "member":
        member_left(db, t, take_back)
    else:
        t.status = "closed"
    db.flush()


def member_left(db: Session, t: Thread, take_back: bool) -> None:
    """Over for the member at once: nothing more from them is passed on and nothing reaches them. The asker sees it at
    noon one to three days later (timing.next_day), like a yes: a conversation that closes the hour a profile vanishes
    or somebody was spoken to would point at one person. Used for ending, taking back and a deleted account alike, so
    the last two look the same."""
    if not t.released:  # the asker never knew about it
        if take_back:
            db.execute(delete(Message).where(Message.thread_id == t.id))
            db.delete(t)
        else:
            t.status = "closed"
        return
    db.execute(delete(Message).where(Message.thread_id == t.id, Message.author_pid == t.member_pid, Message.released.is_(False)))
    if not t.answers_released:
        t.answers, t.answers_release_at = {}, None
    t.closing_take_back = t.closing_take_back or take_back
    if t.closing_at is None:
        t.closing_at = next_day(utcnow())
    if take_back:
        t.member_id = ""  # from now on nothing leads from the conversation to the person


def finish_leaving(db: Session, t: Thread) -> None:
    """The hourly job, once the wait is over."""
    if t.closing_take_back:
        db.execute(delete(Message).where(Message.thread_id == t.id, Message.author_pid == t.member_pid))
        t.member_id, t.answers, t.answers_released = "", {}, False
    t.status, t.closing_at = "closed", None
    db.flush()


REPORT_REASONS = ("spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other")


def report_thread(db: Session, user_id: str, thread_id: str, reason: str, details: str, close: bool) -> dict[str, Any]:
    """Staff learn which side reported, never who (staff.py)."""
    from agora.modules.moderation import api as mod

    t, role = thread_for(db, user_id, thread_id, lock=True)
    if not service.rate_ok(db, user_id, "report", 10):
        raise Conflict("You have sent several reports today. Please contact support.")
    code = reason.strip().lower()
    side = "the asker" if role == "candidate" else "the person who answers"
    said = details.strip() or ("" if code in REPORT_REASONS else reason.strip())
    mod.system_report(db, "other", f"labrefs_thread:{t.id}", code if code in REPORT_REASONS else "other",
                      f"Two-Way References conversation, reported by {side}. {said}"[:2000])
    t.reported_at = utcnow()
    if close and role == "member":
        member_left(db, t, take_back=False)
    elif close:
        t.status = "closed"
    db.flush()
    return {"reported": True}
