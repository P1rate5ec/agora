"""What other modules may call (import lazily). See README.md."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import NotFound

from . import proof, service, views
from .models import Assist


def give(db: Session, giver_id: str, receiver_id: str, text: str, context_kind: str | None = None,
         context_id: str | None = None, link: str | None = None) -> dict[str, Any]:
    """Create a sealed assist (pending the receiver's acceptance). Raises HTTPException on rule failures."""
    return service.give(db, giver_id, receiver_id, text, context_kind, context_id, link)


def summary_for(db: Session, user_id: str, viewer_id: str | None = None) -> dict[str, Any]:
    """Profile summary of accepted, visible assists as `viewer_id` may see it (count, by kind, by giver field,
    recent)."""
    return views.summary(db, user_id, viewer_id)


def verify(db: Session, assist_id: str) -> dict[str, Any]:
    """No permission check: the caller decides who may ask."""
    row = db.get(Assist, assist_id)
    if row is None:
        raise NotFound("assist not found")
    return proof.verify(db, row)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return service.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> int:
    return service.delete_user_data(db, user_id)
