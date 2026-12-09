"""Periodic jobs (listed in api.PERIODIC_JOBS): send the single confirmation e-mail, delete expired sign-ups."""
from __future__ import annotations

import logging
import secrets
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.jobs import commit_point

from . import mailer
from .config import waitlist_settings
from .models import WaitlistEntry
from .service import _bump, _hash, _mail

log = logging.getLogger("agora.waitlist")
BATCH = 100


def send_due_confirmations(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Every minute: one confirmation per pending sign-up, never a second one. Each row is claimed (sent_at set and
    committed inside the worker) before the provider call, so a crash or a parallel worker cannot send it twice.
    A failed send deletes the sign-up (counted as `send_failed`): no retries, the person can simply join again."""
    now = now or utcnow()
    s = waitlist_settings()
    stats = {"sent": 0, "failed": 0}
    ids = list(db.scalars(select(WaitlistEntry.id).where(
        WaitlistEntry.status == "pending", WaitlistEntry.confirmation_sent_at.is_(None),
        WaitlistEntry.expires_at > now).order_by(WaitlistEntry.created_at).limit(BATCH)))
    for entry_id in ids:
        token = secrets.token_urlsafe(32)
        claimed = db.execute(update(WaitlistEntry).where(
            WaitlistEntry.id == entry_id, WaitlistEntry.confirmation_sent_at.is_(None)).values(
            confirmation_sent_at=now, confirm_token_hash=_hash(token)).execution_options(synchronize_session=False))
        if not claimed.rowcount:
            continue
        commit_point(db)  # durable claim before the send (inside the worker; elsewhere a flush)
        entry = db.get(WaitlistEntry, entry_id)
        if entry is None:
            continue
        db.refresh(entry)
        try:
            mailer.get_sender().send(_mail(entry, token, s))
            stats["sent"] += 1
        except Exception as exc:  # noqa: BLE001 - recorded; never retried (at most one confirmation)
            log.warning("waitlist confirmation not sent (%s); sign-up deleted", type(exc).__name__)
            db.delete(entry)
            db.flush()
            _bump(db, "send_failed")
            stats["failed"] += 1
        commit_point(db)
    return stats


def purge_expired(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Hourly: delete unconfirmed sign-ups whose window ended (the address goes with them); count them."""
    now = now or utcnow()
    n = db.execute(delete(WaitlistEntry).where(WaitlistEntry.status == "pending", WaitlistEntry.expires_at <= now)
                   .execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    _bump(db, "expired", n)
    return {"expired": n}
