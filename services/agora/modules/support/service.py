"""Support tickets: members and signed-out visitors write in, staff answer. Free-speech policy: no content filter,
only length limits and a daily cap."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import delivery, mailer
from .models import Message, Ticket

CATEGORIES = ("account", "security", "safety", "billing", "bug", "feature", "privacy", "other")  # what a member may write in about
FEEDBACK = "feedback"  # the "How is Agora working for you?" form (create_feedback), its own topic in the staff queue
QUEUE_CATEGORIES = (*CATEGORIES, FEEDBACK)
FEEDBACK_WORDS = {1: "Very badly", 2: "Badly", 3: "Okay", 4: "Well", 5: "Very well"}
FEEDBACK_DAILY = 2  # apart from the cap on tickets: feedback never uses up a request for help
PRIVACY_KINDS = ("access", "correct", "delete", "withdraw_consent")
STATUSES = ("open", "waiting", "closed")
SIGNED_OUT_CATEGORIES = ("account",)
PRIVACY_DUE_DAYS = 30  # PIPEDA: answer an access request within 30 days
PRIVACY_SOON_DAYS = 7  # staff are reminded from this long before the deadline


def _cap(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def member_daily_cap() -> int:
    return _cap("AGORA_SUPPORT_DAILY_CAP", 5)


def signed_out_daily_cap() -> int:
    return _cap("AGORA_SUPPORT_SIGNED_OUT_DAILY_CAP", 3)


def sender_key(ip: str | None) -> str:
    """Keyed hash of the sender's network prefix (/24 for IPv4, /48 for IPv6). The raw IP is never stored."""
    if not ip:
        return "unknown"
    try:
        addr = ipaddress.ip_address(ip)
        bits = 24 if addr.version == 4 else 48
        prefix = str(ipaddress.ip_network(f"{addr}/{bits}", strict=False))
    except ValueError:
        prefix = "invalid"
    key = hashlib.sha256(("agora-support-ip:" + get_settings().internal_webhook_secret).encode()).digest()
    return hmac.new(key, prefix.encode(), hashlib.sha256).hexdigest()[:32]


def _since() -> datetime:
    return utcnow() - timedelta(days=1)


def _too_many() -> HTTPException:
    return HTTPException(status_code=429, detail="You've opened several requests today. Add to an open one, or try again tomorrow.")


def _privacy_kind(category: str, privacy_kind: str | None) -> str | None:
    if category != "privacy":
        return None
    if privacy_kind not in PRIVACY_KINDS:
        raise HTTPException(status_code=422, detail=f"privacy_kind must be one of {', '.join(PRIVACY_KINDS)}")
    return privacy_kind


def _new(db: Session, *, user_id: str | None, category: str, subject: str, body: str, privacy_kind: str | None,
         email: str | None = None, key: str | None = None) -> Ticket:
    now = utcnow()
    kind = _privacy_kind(category, privacy_kind)
    t = Ticket(user_id=user_id, category=category, privacy_kind=kind, subject=subject.strip(), status="open",
               contact_email=email, sender_key=key, source="member" if user_id else "signed_out",
               last_activity_at=now, due_by=now + timedelta(days=PRIVACY_DUE_DAYS) if kind else None)
    db.add(t)
    db.flush()
    db.add(Message(ticket_id=t.id, author_id=user_id, from_staff=False, body=body.strip()))
    db.flush()
    return t


def create_ticket(db: Session, user_id: str, category: str, subject: str, body: str,
                  privacy_kind: str | None = None) -> Ticket:
    n = db.scalar(select(func.count()).select_from(Ticket).where(
        Ticket.user_id == user_id, Ticket.category != FEEDBACK, Ticket.created_at >= _since()))
    if (n or 0) >= member_daily_cap():
        raise _too_many()
    return _new(db, user_id=user_id, category=category, subject=subject, body=body, privacy_kind=privacy_kind)


def create_feedback(db: Session, user_id: str, rating: int, text: str) -> Ticket:
    """One rating and an optional comment, as an ordinary ticket: staff answer it from the queue, and it is in the
    member's export and deleted with the account."""
    n = db.scalar(select(func.count()).select_from(Ticket).where(
        Ticket.user_id == user_id, Ticket.category == FEEDBACK, Ticket.created_at >= _since()))
    if (n or 0) >= FEEDBACK_DAILY:
        raise HTTPException(status_code=429, detail="Thanks, we already have your feedback for today. You can add to it below, under Support requests.")
    return _new(db, user_id=user_id, category=FEEDBACK, privacy_kind=None,
                subject=f"How Agora is working: {FEEDBACK_WORDS[rating]} ({rating} of 5)", body=text.strip() or "(no comment)")


def create_signed_out(db: Session, ip: str | None, email: str, subject: str, body: str,
                      category: str = "account") -> Ticket:
    if category not in SIGNED_OUT_CATEGORIES:
        raise HTTPException(status_code=401, detail="Sign in to contact us about this. Signed out, we can only help with getting into your account.")
    key = sender_key(ip)
    email = email.strip().lower()
    recent = select(func.count()).select_from(Ticket).where(Ticket.source == "signed_out", Ticket.created_at >= _since())
    by_key = db.scalar(recent.where(Ticket.sender_key == key)) or 0
    by_email = db.scalar(recent.where(Ticket.contact_email == email)) or 0
    if max(by_key, by_email) >= signed_out_daily_cap():
        raise _too_many()
    return _new(db, user_id=None, category=category, subject=subject, body=body, privacy_kind=None, email=email, key=key)


def _get(db: Session, ticket_id: str) -> Ticket:
    t = db.get(Ticket, ticket_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Not found")
    return t


def get_mine(db: Session, user_id: str, ticket_id: str) -> Ticket:
    t = _get(db, ticket_id)
    if t.user_id != user_id:
        raise HTTPException(status_code=404, detail="Not found")
    return t


def list_mine(db: Session, user_id: str) -> list[Ticket]:
    q = select(Ticket).where(Ticket.user_id == user_id).order_by(Ticket.last_activity_at.desc())
    return list(db.scalars(q))


def messages(db: Session, ticket_id: str) -> list[Message]:
    return list(db.scalars(select(Message).where(Message.ticket_id == ticket_id).order_by(Message.created_at, Message.id)))


def member_reply(db: Session, user_id: str, ticket_id: str, body: str) -> Ticket:
    t = get_mine(db, user_id, ticket_id)
    db.add(Message(ticket_id=t.id, author_id=user_id, from_staff=False, body=body.strip()))
    t.status, t.closed_at, t.last_activity_at = "open", None, utcnow()  # a reply reopens a closed ticket
    db.flush()
    return t


def member_close(db: Session, user_id: str, ticket_id: str) -> Ticket:
    t = get_mine(db, user_id, ticket_id)
    t.status, t.closed_at, t.last_activity_at = "closed", utcnow(), utcnow()
    db.flush()
    return t


def queue(db: Session, status: str | None = "open", category: str | None = None) -> list[Ticket]:
    """`open` (waiting on staff) also holds tickets whose e-mailed reply failed: the visitor never got an answer."""
    q = select(Ticket)
    if status == "open":
        q = q.where(or_(Ticket.status == status, Ticket.id.in_(delivery.failed_ticket_ids(db))))
    elif status:
        q = q.where(Ticket.status == status)
    if category:
        q = q.where(Ticket.category == category)
    # Privacy requests with a legal deadline first, then oldest activity first.
    return sorted(db.scalars(q), key=lambda t: (t.due_by is None, t.due_by or t.last_activity_at or t.created_at,
                                               t.last_activity_at or t.created_at))


def staff_reply(db: Session, staff_id: str, ticket_id: str, body: str, status: str = "waiting") -> Ticket:
    t = _get(db, ticket_id)
    if not t.user_id and t.contact_email and not mailer.can_send():
        # Never record a reply the visitor can not receive (production without an SMTP server).
        raise HTTPException(503, "E-mail is not set up on this server, so this visitor cannot be answered yet.")
    msg = Message(ticket_id=t.id, author_id=staff_id, from_staff=True, body=body.strip())
    db.add(msg)
    t.status, t.last_activity_at = status, utcnow()
    t.closed_at = utcnow() if status == "closed" else None
    db.flush()
    if t.user_id:
        notify(db, t.user_id, "support.reply", "Agora support replied", t.subject[:120], {"ticket_id": t.id})
    elif t.contact_email:
        delivery.queue_reply(db, t, msg)  # sent after commit, retried on failure
    return t


def resend_reply(db: Session, ticket_id: str, message_id: str) -> Ticket:
    t = _get(db, ticket_id)
    if not mailer.can_send():
        raise HTTPException(503, "E-mail is not set up on this server, so this reply cannot be sent yet.")
    delivery.resend(db, t, message_id)
    return t


_WORST_FIRST = ("failed", "retrying", "sending", "sent")


def email_delivery(db: Session, tickets: list[Ticket]) -> tuple[dict[str, str], dict[str, str]]:
    """({ticket id: the worst state of its e-mailed replies}, {message id: state}), in two queries."""
    ids = [t.id for t in tickets if t.contact_email and not t.user_id]
    if not ids:
        return {}, {}
    rows = db.execute(select(Message.id, Message.ticket_id).where(Message.ticket_id.in_(ids), Message.from_staff.is_(True))).all()
    states = delivery.states(db, [m for m, _ in rows])
    per_ticket: dict[str, str] = {}
    for m, tid in rows:
        per_ticket[tid] = min(per_ticket.get(tid, "sent"), states[m], key=_WORST_FIRST.index)
    return per_ticket, states


def staff_queue(db: Session, status: str | None, category: str | None) -> list[dict[str, Any]]:
    tickets = queue(db, status, category)
    per_ticket, _ = email_delivery(db, tickets)
    return [{**to_dict(db, t, staff=True), "email_delivery": per_ticket.get(t.id)} for t in tickets]


def open_work(db: Session, since: datetime | None, now: datetime) -> dict[str, Any]:
    """Counts for the staff alert (staffaudit/alerts.py): what waits on staff, and how much of it is newer than `since`."""
    def count(*where: Any) -> int:
        return int(db.scalar(select(func.count()).select_from(Ticket).where(*where)) or 0)

    waiting, privacy = Ticket.status == "open", Ticket.category == "privacy"
    fresh = [Ticket.last_activity_at <= now] + ([Ticket.last_activity_at > since] if since else [])
    dated = (Ticket.status != "closed", Ticket.due_by.is_not(None))
    return {"tickets": count(waiting, ~privacy), "tickets_new": count(waiting, ~privacy, *fresh),
            "privacy": count(waiting, privacy), "privacy_new": count(waiting, privacy, *fresh),
            "privacy_overdue": count(*dated, Ticket.due_by <= now),
            "privacy_due_soon": count(*dated, Ticket.due_by > now, Ticket.due_by <= now + timedelta(days=PRIVACY_SOON_DAYS)),
            "replies_failed": count(Ticket.id.in_(delivery.failed_ticket_ids(db)))}


def waiting(db: Session) -> dict[str, dict[str, Any]]:
    def one(*where: Any) -> dict[str, Any]:
        since = func.min(func.coalesce(Ticket.last_activity_at, Ticket.created_at))
        n, oldest = db.execute(select(func.count(), since).where(*where)).one()
        return {"count": int(n), "oldest_at": oldest}

    unanswered = Ticket.status == "open"
    return {"tickets": one(unanswered, Ticket.category.not_in(("privacy", FEEDBACK))),
            "privacy": one(unanswered, Ticket.category == "privacy"), "feedback": one(unanswered, Ticket.category == FEEDBACK),
            "replies_failed": one(Ticket.id.in_(delivery.failed_ticket_ids(db)))}


def set_status(db: Session, ticket_id: str, status: str) -> Ticket:
    t = _get(db, ticket_id)
    t.status, t.last_activity_at = status, utcnow()
    t.closed_at = utcnow() if status == "closed" else None
    db.flush()
    return t


def to_dict(db: Session, t: Ticket, *, staff: bool = False, with_messages: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": t.id, "category": t.category, "privacy_kind": t.privacy_kind, "subject": t.subject, "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "last_activity_at": t.last_activity_at.isoformat() if t.last_activity_at else None,
        "due_by": t.due_by.isoformat() if t.due_by else None,
    }
    if staff:
        out.update(user_id=t.user_id, source=t.source, contact_email=t.contact_email)
    states: dict[str, str] = {}
    if staff and with_messages:  # None: nothing goes out by e-mail for this ticket
        per_ticket, states = email_delivery(db, [t])
        out["email_delivery"] = per_ticket.get(t.id)
    if with_messages:
        out["messages"] = [
            {"id": m.id, "from_staff": m.from_staff, "body": m.body,
             "created_at": m.created_at.isoformat() if m.created_at else None,
             **({"author_id": m.author_id, "email_delivery": states.get(m.id)} if staff else {})}
            for m in messages(db, t.id)
        ]
    return out


def erase_user(db: Session, user_id: str) -> int:
    tickets = list(db.scalars(select(Ticket).where(Ticket.user_id == user_id)))
    for t in tickets:
        for m in messages(db, t.id):
            db.delete(m)
        db.delete(t)
    db.flush()
    return len(tickets)


def signed_out_retention_days() -> int:
    """Days a CLOSED signed-out ticket keeps the visitor's e-mail address and messages
    (`AGORA_SUPPORT_SIGNED_OUT_RETENTION_DAYS`, default 180, minimum 1; the period is a legal choice to confirm)."""
    return max(1, _cap("AGORA_SUPPORT_SIGNED_OUT_RETENTION_DAYS", 180))


def purge_signed_out(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily job: delete signed-out tickets (address, sender key, messages) closed longer ago than the retention
    period. Open and waiting tickets are never touched. A reply still waiting to be e-mailed finds no ticket and
    sends nothing."""
    cutoff = (now or utcnow()) - timedelta(days=signed_out_retention_days())
    old = list(db.scalars(select(Ticket).where(Ticket.user_id.is_(None), Ticket.status == "closed",
                                              Ticket.closed_at.is_not(None), Ticket.closed_at < cutoff)))
    for t in old:
        for m in messages(db, t.id):
            db.delete(m)
        db.delete(t)
    db.flush()
    return {"purged": len(old)}


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return {"tickets": [to_dict(db, t, with_messages=True) for t in list_mine(db, user_id)]}
