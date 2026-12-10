"""What other modules may call (import lazily). See README.md."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import service


def avatar_for(db: Session, user_id: str, viewer_id: str | None) -> dict[str, Any] | None:
    """{user_id, mode: photo|builder, spec, photo_url|None} as `viewer_id` may see it; None if hidden (blocked)."""
    return service.public_view(db, user_id, viewer_id)


def avatars_for(db: Session, user_ids: list[str], viewer_id: str | None) -> dict[str, dict[str, Any] | None]:
    return service.many(db, user_ids, viewer_id)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return service.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> int:
    return service.delete_user_data(db, user_id)
