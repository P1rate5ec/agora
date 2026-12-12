"""Removal and restore by staff or a community's admins, and the staff view of one item (split from service.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import NotFound

from .models import Question, QuestionPost


# ---------------------------------------------------------------- staff (legal floor only)
def staff_set_removed(db: Session, kind: str, target_id: str, removed: bool, reason: str) -> dict[str, Any]:
    """Moderators remove content that crosses the legal floor or Agora's one rule (direct incitement to violence).
    Removal hides it from everyone but its author, who sees the reason. Restore undoes it."""
    return set_removed(db, kind, target_id, removed, reason, "staff")


def set_removed(db: Session, kind: str, target_id: str, removed: bool, reason: str, by: str) -> dict[str, Any]:
    """Remove (by staff or a community's admins) or restore. Publishes questions.status_changed for Radiants."""
    row = db.get(Question if kind == "question" else QuestionPost, target_id)
    if row is None or row.status == "deleted":
        raise NotFound("not found")
    row.removed_by = by if removed else ""
    if kind == "question":
        row.status, row.removed_reason = ("removed", reason[:200]) if removed else ("open", "")
    else:
        q = db.get(Question, row.question_id)
        was_visible = row.status == "visible"
        row.status, row.removed_reason = ("removed", reason[:200]) if removed else ("visible", "")
        if q is not None and row.kind == "answer" and was_visible != (row.status == "visible"):
            q.answer_count = max(0, (q.answer_count or 0) + (1 if row.status == "visible" else -1))
        if q is not None and removed and q.accepted_post_id == row.id:
            q.accepted_post_id = None
    db.flush()
    events.publish(db, "questions.status_changed", {"target_kind": "question" if kind == "question" else "post",
                                                    "target_id": target_id, "status": "removed" if removed else "visible",
                                                    "removed_by": by})
    return {"id": target_id, "kind": kind, "status": row.status, "author_id": row.author_id}


def staff_view(db: Session, kind: str, target_id: str) -> dict[str, Any]:
    row = db.get(Question if kind == "question" else QuestionPost, target_id)
    if row is None:
        raise NotFound("not found")
    out: dict[str, Any] = {"id": row.id, "kind": kind, "status": row.status, "author_id": row.author_id,
                           "anonymous": row.anonymous, "body": row.body, "removed_reason": row.removed_reason,
                           "created_at": row.created_at.isoformat() if row.created_at else None}
    if isinstance(row, Question):
        out.update({"title": row.title, "audience": row.audience, "group_id": row.group_id})
    else:
        # Review L8: never who is shadowed (that would tell staff who blocked whom); moderation does not need it.
        out.update({"question_id": row.question_id, "parent_id": row.parent_id})
    return out
