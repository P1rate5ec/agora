"""Functions other modules may call, and the module's periodic jobs (see README.md)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import jobs, membership, staff


def summary(db: Session) -> dict[str, Any]:
    """Waitlist counts (open state, confirmed by field, pending, anonymous removal counts). No address."""
    return staff.summary(db)


def mark_joined(db: Session, email: str | None) -> bool:
    """This person has an Agora account now: their waitlist entry is deleted (only the anonymous count `joined` goes
    up). True when there was one. Call it only for an address the person has proved is theirs."""
    return membership.remove(db, email, "joined")


def erase_for_user(db: Session, user_id: str, email: str | None = None) -> bool:
    """Delete the waitlist entry of this account's e-mail address (or of `email`, when the account row no longer has
    it). True when there was one. The `user.deleted` handler calls it; safe to call again."""
    return membership.remove(db, email or membership.user_email(db, user_id), "erased")


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """The member's own waitlist entry, if their address is still on the list (account data export)."""
    return membership.export(db, user_id)


PERIODIC_JOBS = [("waitlist.send_confirmations", jobs.send_due_confirmations, 60),
                 ("waitlist.purge_expired", jobs.purge_expired, 3600),
                 ("waitlist.retention", membership.retention, 86400)]
