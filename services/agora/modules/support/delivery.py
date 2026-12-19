"""Delivery of a staff reply to a signed-out visitor's e-mail address, after the reply is committed.

The side-effect row carries ids only (never the address or the text). The core runner retries a failed send and marks
the row dead after its attempt budget; the ticket then shows `email_delivery: "failed"` to staff through the dead
letters list. A retry reuses the same Message-ID (the reply's id), so a receiving server sees one message.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import sideeffects

from .mailer import get_mailer
from .models import Message, Ticket

KIND = "support.email_reply"


def queue_reply(db: Session, ticket: Ticket, message: Message) -> None:
    sideeffects.enqueue(db, KIND, {"ticket_id": ticket.id, "message_id": message.id}, key=f"{KIND}:{message.id}")


@sideeffects.handler(KIND)
def _send_reply(db: Session, payload: dict[str, Any]) -> None:
    ticket = db.get(Ticket, str(payload.get("ticket_id") or ""))
    message = db.get(Message, str(payload.get("message_id") or ""))
    if ticket is None or message is None or not ticket.contact_email or not message.from_staff:
        return  # the ticket or its address was erased since: nothing to send
    get_mailer().send(ticket.contact_email, f"Re: {ticket.subject}", message.body, key=message.id)
