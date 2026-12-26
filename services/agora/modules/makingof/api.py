"""Functions other modules may call."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import privacy, timeline


def timeline_for(db: Session, group_id: str, requester_id: str, manuscript_id: str | None = None,
                 subject_id: str | None = None) -> list[dict[str, Any]]:
    """Timeline items for a group (caller must have checked membership). Private items only with their owner's opt-in."""
    return timeline.collect(db, group_id, requester_id, manuscript_id, subject_id)[0]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return privacy.export(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    privacy.erase(db, user_id)
