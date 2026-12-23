"""Delivery of a staff reply to a signed-out visitor's e-mail address, after the reply is committed.

The side-effect row carries ids only (never the address or the text). The core runner retries a failed send and marks
the row dead after its attempt budget. `states` tells staff where each reply stands (the ticket view and the queue show
it as `email_delivery`) and `resend` gives a failed one a fresh attempt budget. A retry reuses the same Message-ID (the
reply's id), so a receiving server sees one message.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.errors import Conflict, NotFound
from agora.core.sideeffects import SideEffect

from .mailer import get_mailer
from .models import Message, Ticket

KIND = "support.email_reply"


def _key(message_id: str) -> str:
    return f"{KIND}:{message_id}"


def queue_reply(db: Session, ticket: Ticket, message: Message) -> None:
    sideeffects.enqueue(db, KIND, {"ticket_id": ticket.id, "message_id": message.id}, key=_key(message.id))


@sideeffects.handler(KIND)
def _send_reply(db: Session, payload: dict[str, Any]) -> None:
    ticket = db.get(Ticket, str(payload.get("ticket_id") or ""))
    message = db.get(Message, str(payload.get("message_id") or ""))
    if ticket is None or message is None or not ticket.contact_email or not message.from_staff:
        return  # the ticket or its address was erased since: nothing to send
    get_mailer().send(ticket.contact_email, f"Re: {ticket.subject}", message.body, key=message.id)


# sending = queued, first attempt running or due | retrying = a send failed, trying again | failed = given up | sent
def states(db: Session, message_ids: list[str]) -> dict[str, str]:
    """{message id: state} for staff replies that go out by e-mail. Finished rows are deleted after the retention
    period, waiting and failed ones never are, so a reply without a row was sent."""
    out = dict.fromkeys(message_ids, "sent")
    if not message_ids:
        return out
    rows = db.scalars(select(SideEffect).where(SideEffect.key.in_([_key(m) for m in message_ids]))
                      .order_by(SideEffect.created_at))
    for r in rows:
        state = {"dead": "failed", "done": "sent"}.get(r.status, "retrying" if r.attempts else "sending")
        out[r.key.removeprefix(f"{KIND}:")] = state
    return out


def resend(db: Session, ticket: Ticket, message_id: str) -> None:
    """Try a failed reply again (the worker sends it within a minute). Conflict when it is not in the failed state."""
    message = db.get(Message, message_id)
    if message is None or message.ticket_id != ticket.id or not message.from_staff or not ticket.contact_email:
        raise NotFound("Not found")
    dead = list(db.scalars(select(SideEffect.id).where(SideEffect.key == _key(message.id), SideEffect.status == "dead")))
    if not dead:
        raise Conflict("This reply is not waiting to be sent again.")
    sideeffects.replay_dead(db, dead)


def failed_ticket_ids(db: Session) -> set[str]:
    """Tickets with a reply that was given up. A ticket staff closed afterwards (a decision, not the "close" that came
    with the reply itself) no longer counts."""
    dead = db.scalars(select(SideEffect.payload).where(SideEffect.kind == KIND, SideEffect.status == "dead"))
    ids = [str(p["message_id"]) for p in dead if p.get("message_id")]
    if not ids:
        return set()
    rows = db.execute(select(Ticket.id, Ticket.status, Ticket.closed_at, Message.created_at)
                      .join(Message, Message.ticket_id == Ticket.id).where(Message.id.in_(ids)))
    return {tid for tid, status, closed_at, written_at in rows
            if not (status == "closed" and closed_at and closed_at > written_at + timedelta(minutes=1))}
