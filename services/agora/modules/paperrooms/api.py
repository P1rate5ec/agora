"""Functions other modules may call."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import service
from .privacy import delete_user_data, export_user_data
from .scheduler import schedule_due_sessions

__all__ = ["delete_user_data", "export_user_data", "room_for_paper", "schedule_due_sessions"]


def room_for_paper(db: Session, identifier: str, creator_id: str) -> dict[str, Any]:
    """Create or reuse the person's own paper room for a DOI/arXiv identifier. Returns the room view plus `created`."""
    room, created = service.room_for_paper_obj(db, identifier, creator_id)
    return {**service.room_view(db, room, creator_id), "created": created}
