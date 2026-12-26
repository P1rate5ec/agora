"""Staff work: reported conversations, labs that must go, and numbers. Staff never see who the two people are, only
which side they are on. Reading a conversation is recorded with a reason; the audit entry names the conversation and
says that no identity was shown, because an entry naming the two people would itself undo the anonymity."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.errors import NotFound
from agora.core.ids import utcnow
from agora.modules.staffaudit import api as staffaudit

from . import service
from .conversations import forgotten, is_open, kept
from .models import Affiliation, Barred, Inquiry, Lab, Message, Thread
from .timing import aware

FEW = 3


def _reported(db: Session, thread_id: str) -> Thread:
    t = next(iter(kept(db, Thread.id == thread_id)), None)
    if t is None or t.reported_at is None:  # a conversation nobody reported is nobody's business
        raise NotFound(service.NOT_FOUND)
    return t


def reported(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(Thread).where(Thread.reported_at.is_not(None), ~forgotten(utcnow()))
                      .order_by(Thread.reported_at.desc()).limit(100)).scalars()
    return [{"id": t.id, "reported_on": aware(t.reported_at).date().isoformat(), "status": "open" if is_open(t) else "closed"}
            for t in rows]


def read(db: Session, p: Principal, thread_id: str, reason: str) -> dict[str, Any]:
    t = _reported(db, thread_id)
    staffaudit.break_glass(db, p, "labrefs.read_reported", [], ("labrefs_thread", t.id), reason)
    inq = db.get(Inquiry, t.inquiry_id)
    lab = db.get(Lab, inq.lab_id) if inq else None
    msgs = db.execute(select(Message).where(Message.thread_id == t.id).order_by(Message.created_at, Message.id)).scalars()
    return {"id": t.id, "lab_name": lab.name if lab else "", "lab_id": lab.id if lab else None,
            "status": "open" if is_open(t) else "closed", "answers": t.answers or None,
            "messages": [{"role": "candidate" if m.author_pid == t.candidate_pid else "member", "body": m.body,
                          "day": aware(m.created_at).date().isoformat()} for m in msgs]}


def close(db: Session, p: Principal, thread_id: str, reason: str, bar: str | None) -> dict[str, Any]:
    """Ends it; `bar` ("candidate" | "member") also stops that side from using the feature again."""
    t = _reported(db, thread_id)
    staffaudit.break_glass(db, p, "labrefs.close_reported", [], ("labrefs_thread", t.id), reason)
    t.status = "closed"
    uid = {"candidate": t.candidate_id, "member": t.member_id}.get(bar or "")
    if uid and db.execute(select(Barred.id).where(Barred.user_id == uid)).first() is None:
        db.add(Barred(user_id=uid))
    db.flush()
    return {"status": "closed"}


def hide_lab(db: Session, p: Principal, lab_id: str, hidden: bool, reason: str) -> dict[str, Any]:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise NotFound(service.NOT_FOUND)
    staffaudit.break_glass(db, p, "labrefs.hide_lab", [], ("labrefs_lab", lab.id), reason)
    lab.hidden, lab.pool_open, lab.pool_checked_at = hidden, False, None
    if hidden:
        ids = select(Inquiry.id).where(Inquiry.lab_id == lab.id)
        db.execute(update(Thread).where(Thread.inquiry_id.in_(ids)).values(status="closed").execution_options(synchronize_session="fetch"))
        db.execute(update(Inquiry).where(Inquiry.lab_id == lab.id).values(status="closed").execution_options(synchronize_session="fetch"))
    db.flush()
    return {"hidden": lab.hidden}


def _shown(n: int) -> int | str:
    return n if n == 0 or n >= FEW else f"fewer than {FEW}"


def outcomes(db: Session) -> dict[str, Any]:
    """Counts only, small ones blurred. Over what is still kept (cleanup.py), so roughly the last three months."""
    def count(stmt: Any) -> int:
        return db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()

    return {"labs": _shown(count(select(Lab.id))), "labs_open": _shown(count(select(Lab.id).where(Lab.pool_open.is_(True)))),
            "verified_people": _shown(count(select(Affiliation.id).where(Affiliation.verified_at.is_not(None)))),
            "inquiries": _shown(count(select(Inquiry.id))),
            "inquiries_answered": _shown(count(select(Thread.inquiry_id).where(Thread.answers_released.is_(True)).distinct())),
            "reported": _shown(count(select(Thread.id).where(Thread.reported_at.is_not(None))))}
