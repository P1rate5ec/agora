"""Functions other modules may call."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import crashes, service


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """The member's own tickets and messages (staff author ids left out), for the account data export."""
    return service.export_user_data(db, user_id)


def open_ticket_count(db: Session, user_id: str) -> int:
    """How many of the member's tickets are not closed."""
    return sum(1 for t in service.list_mine(db, user_id) if t.status != "closed")


def open_work(db: Session, since, now) -> dict[str, Any]:
    """Counts only, for the staff alert: tickets and privacy requests waiting on staff (and how many are newer than
    `since`), privacy requests past or near their deadline, e-mailed replies that failed."""
    return service.open_work(db, since, now)


def waiting(db: Session) -> dict[str, dict[str, Any]]:
    """{"tickets" | "privacy" | "feedback": {"count", "oldest_at"}} waiting on staff, and "replies_failed": e-mailed
    replies that were given up. Counts and times only."""
    return service.waiting(db)


def crashes_in_days(db: Session, days: int) -> int:
    """How often the web app showed its error page in the last `days` days."""
    return int(crashes.summary(db, days)["total"])


def purge_signed_out(db: Session, now=None) -> dict[str, int]:
    """Job: delete closed signed-out tickets (the visitor's e-mail address and messages) after the retention period."""
    return service.purge_signed_out(db, now=now)


PERIODIC_JOBS = [("support.purge_signed_out", purge_signed_out, 86400),
                 ("support.purge_crash_counts", crashes.purge, 86400)]
