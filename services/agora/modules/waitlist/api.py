"""Functions other modules may call, and the module's periodic jobs (see README.md)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from . import invite_jobs, invite_limits, invites, jobs, membership, staff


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


def invite_usable(db: Session, code: str | None, now: datetime | None = None) -> bool:
    """Would this invite code admit someone now? Reads only."""
    return invites.usable(db, code, now)


def use_invite(db: Session, code: str | None, user_id: str, now: datetime | None = None) -> bool:
    """Use the code up for this account (account/admission.py). True for exactly one caller."""
    return invites.use(db, code, user_id, now)


def allow_invite_try(app_state: Any, ip: str | None, user_id: str) -> bool:
    """Count one try of an invite code by this account and network; False when there were too many."""
    return invite_limits.allow_try(app_state, ip, user_id)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """The member's own waitlist entry, if their address is still on the list, and the invite they used."""
    return {**membership.export(db, user_id), **invites.export_for(db, user_id)}


def confirmed_times(db: Session) -> list[datetime]:
    """When each address still on the waitlist was confirmed. Times only: no address, no id."""
    return invites.confirmed_times(db)


def invites_sent(db: Session) -> list[tuple[datetime, str | None, bool]]:
    """Every invite that reached or may still reach someone: (when staff made it, the member who used it or None,
    whether it replaced a waitlist entry that is gone). Never an address."""
    return invites.sent_out(db)


def undelivered_invites(db: Session) -> dict[str, Any]:
    """{"count", "oldest_at"} of invite e-mails that were refused or may not have arrived."""
    return invites.undelivered(db)


PERIODIC_JOBS = [("waitlist.send_confirmations", jobs.send_due_confirmations, 60),
                 ("waitlist.purge_expired", jobs.purge_expired, 3600),
                 ("waitlist.send_invites", invite_jobs.send_invites, 60),
                 ("waitlist.retention", membership.retention, 86400)]
