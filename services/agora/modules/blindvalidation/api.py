"""Functions other modules may call (Blind Validation)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import lifecycle, people, views
from .common import PAYMENT_RULE as PAYMENT_RULE  # noqa: PLC0414 - re-export


def study_status(db: Session, study_id: str) -> dict:
    """No permission check: callers must check the viewer is the team or the lab."""
    return views.study_status(db, study_id)


def lab_conflicts(db: Session, team_id: str, lab_id: str) -> list[str]:
    return people.lab_conflicts(db, team_id, lab_id)


def advance_due(db: Session, now=None) -> dict[str, int]:
    """Job: invitations nobody answered, reminders, deadlines, late openings, publication, money that is still moving."""
    return lifecycle.advance_due(db, now)


PERIODIC_JOBS = [("blindvalidation.advance_due", advance_due, 900)]


def export_user_data(db: Session, user_id: str) -> dict:
    return views.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    lifecycle.delete_user_data(db, user_id)
