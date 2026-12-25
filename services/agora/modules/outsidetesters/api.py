"""Functions other modules may call. See README.md."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import findings, hazards, lifecycle, views
from .models import Programme


def badge(db: Session, programme_id: str) -> dict | None:
    """Public counts only: {text, note, verified_testers, accepted_findings, overdue_findings, ...}."""
    p = db.get(Programme, programme_id)
    return findings.badge(db, p) if p else None


def hazard_reasons(text: str) -> list[str]:
    return hazards.hazard_reasons(text)


def advance_due(db: Session, now=None) -> dict[str, int]:
    """Job: reminders, overdue answers and decisions, public dates, expired sessions and unanswered requests."""
    return lifecycle.advance_due(db, now)


PERIODIC_JOBS = [("outsidetesters.advance_due", advance_due, 900)]


def export_user_data(db: Session, user_id: str) -> dict:
    return views.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    lifecycle.delete_user_data(db, user_id)
