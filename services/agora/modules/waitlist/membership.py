"""The waitlist entry of someone who has an account: removed when they join, erased with the account, exported with
their data; and the retention of confirmed addresses."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User

from . import wording
from .addresses import InvalidEmail, normalise_email
from .config import waitlist_settings
from .models import WaitlistEntry
from .service import _bump, aware


def _address(email: str | None) -> str | None:
    try:
        return normalise_email(email or "")
    except InvalidEmail:
        return None


def remove(db: Session, email: str | None, counter: str) -> bool:
    """Delete the entry of this address and count it anonymously under `counter`. True when there was one."""
    address = _address(email)
    if address is None:
        return False
    n = db.execute(delete(WaitlistEntry).where(WaitlistEntry.email == address)
                   .execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    _bump(db, counter, n)
    return bool(n)


def user_email(db: Session, user_id: str) -> str | None:
    user = db.get(User, user_id)
    return None if user is None or user.is_agent else user.email


def export(db: Session, user_id: str) -> dict[str, Any]:
    address = _address(user_email(db, user_id))
    e = db.scalar(select(WaitlistEntry).where(WaitlistEntry.email == address)) if address else None
    if e is None:
        return {"entry": None}

    def iso(dt: datetime | None) -> str | None:
        return (aware(dt) or dt).isoformat() if dt else None

    return {"entry": {"email": e.email, "field": e.field, "field_other": e.field_other, "lang": e.lang,
                      "confirmed": e.status == "confirmed", "consent_version": e.consent_version,
                      "consent_text": wording.consent_text(e.consent_version, e.lang, e.consent_sender),
                      "consented_at": iso(e.consented_at), "confirmation_sent_at": iso(e.confirmation_sent_at),
                      "confirmed_at": iso(e.confirmed_at)}}


def retention(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily: entries of people who are members by now (missed events, a changed e-mail address), and confirmed
    addresses older than AGORA_WAITLIST_CONFIRMED_DAYS (0 = keep, the default until the lawyer sets the period)."""
    now, days = now or utcnow(), waitlist_settings().confirmed_days
    members = select(func.lower(User.email)).where(User.status == "active", User.age_checked.is_(True),
                                                   User.is_agent.is_(False), User.email.is_not(None))
    joined = db.execute(delete(WaitlistEntry).where(WaitlistEntry.email.in_(members))
                        .execution_options(synchronize_session=False)).rowcount or 0
    retired = 0
    if days > 0:
        retired = db.execute(delete(WaitlistEntry).where(
            WaitlistEntry.status == "confirmed", WaitlistEntry.confirmed_at < now - timedelta(days=days))
            .execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    _bump(db, "joined", joined)
    _bump(db, "retired", retired)
    return {"joined": joined, "retired": retired}
