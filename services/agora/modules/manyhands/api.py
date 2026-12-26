"""Functions other modules may call. See README.md."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import privacy, release, views
from .models import MHStudy


def study_summary(db: Session, study_id: str) -> dict | None:
    s = db.get(MHStudy, study_id)
    return views.study_view(db, s) if s and s.status != "draft" else None


def release_due(db: Session) -> int:
    """Job: release what is due, remind labs whose data is due soon, tell proposers who are short of labs.
    Returns the number released."""
    return release.run_due(db)


def export_user_data(db: Session, user_id: str) -> dict:
    return privacy.export_for(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    privacy.delete_for(db, user_id)
