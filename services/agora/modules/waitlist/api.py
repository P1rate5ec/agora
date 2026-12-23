"""Functions other modules may call, and the module's periodic jobs (see README.md)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from . import invite_jobs, invite_limits, invites, jobs, staff


def summary(db: Session) -> dict[str, Any]:
    """Waitlist counts (open state, confirmed by field, pending, anonymous removal counts). No address."""
    return staff.summary(db)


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
    """The invite the member used, and their waitlist sign-up when it is their own address."""
    return invites.export_for(db, user_id)


PERIODIC_JOBS = [("waitlist.send_confirmations", jobs.send_due_confirmations, 60),
                 ("waitlist.purge_expired", jobs.purge_expired, 3600),
                 ("waitlist.send_invites", invite_jobs.send_invites, 60)]
