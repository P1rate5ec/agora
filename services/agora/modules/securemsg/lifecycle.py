"""Expiry, account changes, export and reports."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User

from . import devices, groups, mailbox, policy
from .models import (
    INVITED,
    PENDING,
    REVOKED,
    SecuremsgChallenge,
    SecuremsgDelivery,
    SecuremsgDevice,
    SecuremsgGroup,
    SecuremsgGroupMember,
    SecuremsgKeyEvent,
    SecuremsgKeyOwner,
    SecuremsgMessage,
)
from .policy import Rejected

STALE_DAYS = 30  # unapproved devices, unanswered invitations, removed devices' public keys
MAX_REPORT_MESSAGES, MAX_REPORT_CHARS = 10, 1500


def purge_expired(db: Session) -> int:
    """Hourly. Deletes expired mail, messages nobody waits for any more, and stale leftovers. Returns expired deliveries.
    Reads only this module's tables and flags, so it is safe to run while the feature is switched off."""
    now, stale = utcnow(), utcnow() - timedelta(days=STALE_DAYS)
    quiet = {"synchronize_session": False}
    n = mailbox.drop_deliveries(db, SecuremsgDelivery.expires_at <= now)
    waiting = select(SecuremsgDelivery.message_id)
    db.execute(delete(SecuremsgMessage).where((SecuremsgMessage.expires_at <= now) | SecuremsgMessage.id.notin_(waiting))
               .execution_options(**quiet))
    db.execute(delete(SecuremsgDelivery).where(SecuremsgDelivery.message_id.notin_(select(SecuremsgMessage.id)))
               .execution_options(**quiet))
    db.execute(delete(SecuremsgChallenge).where(SecuremsgChallenge.expires_at <= now).execution_options(**quiet))
    used = select(SecuremsgMessage.sender_device_id)
    db.execute(delete(SecuremsgDevice).where(
        SecuremsgDevice.state == REVOKED, SecuremsgDevice.revoked_at <= stale, SecuremsgDevice.id.notin_(used))
        .execution_options(**quiet))
    for user_id, device_id in db.execute(select(SecuremsgDevice.user_id, SecuremsgDevice.id).where(
            SecuremsgDevice.state == PENDING, SecuremsgDevice.created_at <= stale)).all():
        devices.revoke_device(db, user_id, device_id)
    for m in db.scalars(select(SecuremsgGroupMember).where(
            SecuremsgGroupMember.state == INVITED, SecuremsgGroupMember.changed_at <= stale)).all():
        group = db.get(SecuremsgGroup, m.conv_id)
        db.delete(m)
        if group is not None:
            group.version += 1
    db.flush()
    return n


def erase_user(db: Session, user_id: str) -> None:
    mailbox.drop_sent_by(db, user_id)
    mailbox.drop_deliveries(db, SecuremsgDelivery.recipient_user_id == user_id)
    groups.erase_user(db, user_id)
    for table in (SecuremsgDevice, SecuremsgKeyOwner, SecuremsgKeyEvent, SecuremsgChallenge):
        db.execute(delete(table).where(table.user_id == user_id).execution_options(synchronize_session="fetch"))
    db.flush()


def on_banned(db: Session, user_id: str) -> None:
    """State-based (the event may arrive late): mail a banned member sent is deleted before anyone picks it up."""
    user = db.get(User, user_id)
    if user is None or user.status == "banned":
        mailbox.drop_sent_by(db, user_id)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """Public keys, device history and groups. Messages are ciphertext held briefly for delivery (only counted here):
    the readable copies are on the member's own devices."""
    devs = devices.live_devices(db, user_id, (devices.ACTIVE, PENDING))
    member = db.execute(select(SecuremsgGroupMember.conv_id, SecuremsgGroupMember.state, SecuremsgGroupMember.changed_at).where(
        SecuremsgGroupMember.user_id == user_id)).all()
    waiting = db.scalars(select(SecuremsgDelivery.id).where(SecuremsgDelivery.recipient_user_id == user_id)).all()
    sent = db.scalars(select(SecuremsgMessage.id).where(SecuremsgMessage.sender_user_id == user_id)).all()
    history = db.scalars(select(SecuremsgKeyEvent.entry).where(SecuremsgKeyEvent.user_id == user_id).order_by(SecuremsgKeyEvent.seq))
    return {"devices": [devices.own_view(d) for d in devs], "device_history": list(history),
            "groups": [{"id": c, "state": s, "since": devices._iso(at)} for c, s, at in member],
            "waiting_for_me": len(waiting), "sent_and_not_picked_up": len(sent)}


# ---------------------------------------------------------------- reports
def report(db: Session, reporter: str, user_id: str, reason: str, note: str, messages: list[dict[str, Any]]) -> str:
    """A report to Agora staff. Only text the reporter chose is attached; the server cannot check it, and says so."""
    mod = policy.moderation()
    if mod is None or db.get(User, user_id) is None:
        raise LookupError("member not found")
    if len(messages) > MAX_REPORT_MESSAGES or len(note) + sum(len(m["body"]) for m in messages) > MAX_REPORT_CHARS:
        raise Rejected("bad_message", f"Choose up to {MAX_REPORT_MESSAGES} messages and {MAX_REPORT_CHARS} characters in all.")
    policy.limit(db, reporter, "report", 20, 86400)
    lines = [f"Secure message report. {len(messages)} message(s) attached by the reporter; Agora cannot check their text."]
    if note.strip():
        lines.append(f"Note: {note.strip()}")
    for m in messages:
        lines.append(f"[{m['sent']}] {m['body']}")
    return mod.report(db, reporter, "user", user_id, reason, "\n".join(lines))
