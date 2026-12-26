"""Addresses Agora must not write to: the mailbox does not exist (bounce) or its owner reported us as spam (complaint).

Two ways in: the relay refuses the recipient for good while we send (mail.py), or the relay's provider reports it later
through `POST /v1/notifications/mail-events` (`record`). Kept by a keyed hash of the address, never the address.
- bounce: nothing is sent there any more;
- complaint: only security notices about the account are.
The member sees it in Settings and can start again (`retry`, a few times a day), or change their address: a new address
has a new hash. Writing on to dead mailboxes gets the whole site's mail refused, so this is not optional."""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.core.models import User

from .models import MailSuppression

BOUNCE, COMPLAINT = "bounce", "complaint"
RETRIES_PER_DAY = 3


def _hash(address: str) -> str:
    s = get_settings()
    key = (s.secrets_key or s.internal_webhook_secret).encode()
    return hmac.new(key, b"agora.notifications.mailbox:" + address.strip().lower().encode(), hashlib.sha256).hexdigest()


def reason_for(db: Session, address: str | None) -> str | None:
    """bounce | complaint | None."""
    if not address:
        return None
    return db.scalar(select(MailSuppression.reason).where(MailSuppression.address_hash == _hash(address)))


def may_mail(db: Session, address: str, security: bool = False) -> bool:
    reason = reason_for(db, address)
    return reason is None or (security and reason == COMPLAINT)


def record(db: Session, address: str, reason: str, now: datetime | None = None) -> bool:
    """Stop writing to `address`. True when this is news. A complaint wins over a bounce, never the other way round:
    a mailbox that complained exists."""
    if reason not in (BOUNCE, COMPLAINT) or address.count("@") != 1:
        return False
    row = db.scalar(select(MailSuppression).where(MailSuppression.address_hash == _hash(address)))
    if row is not None:
        if row.reason == reason or reason == BOUNCE:
            return False
        row.reason, row.created_at = reason, now or utcnow()
        db.flush()
        return True
    try:
        with db.begin_nested():
            db.add(MailSuppression(address_hash=_hash(address), reason=reason, created_at=now or utcnow()))
            db.flush()
    except IntegrityError:  # reported twice at once
        return False
    return True


def retry(db: Session, user: User) -> bool:
    """The member says their mailbox works again (or takes back a complaint). False: asked too often today."""
    from agora.modules.moderation import api as moderation

    if not user.email or reason_for(db, user.email) is None:
        return True
    if not moderation.allow_action(db, user.id, "notifications.mail_retry", RETRIES_PER_DAY, 86400):
        return False
    db.execute(delete(MailSuppression).where(MailSuppression.address_hash == _hash(user.email)))
    db.flush()
    return True


def events_secret() -> str:
    """AGORA_MAIL_EVENTS_SECRET: what the mail provider's webhook (or a small adapter in front of it) sends along."""
    return os.environ.get("AGORA_MAIL_EVENTS_SECRET", "").strip()
