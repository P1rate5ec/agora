"""Functions other modules may call."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import documents, interview, lifecycle


def start_exit_interview(db: Session, group_id: str, leaver_id: str) -> str | None:
    """Start (or return the open) exit interview for a leaver. None for AI agents / closed or unknown accounts."""
    iv = interview.start(db, group_id, leaver_id)
    return iv.id if iv else None


def approved_handovers(db: Session, group_id: str, viewer_id: str) -> list[dict]:
    """Filed handover documents of a group (viewer must be a member)."""
    return documents.group_handovers(db, group_id, viewer_id)


def export_user_data(db: Session, user_id: str) -> dict:
    return lifecycle.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    lifecycle.delete_user_data(db, user_id)
