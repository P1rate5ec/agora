"""Save a question for later (a private bookmark). Only the member who saved it ever learns of it: no count, no event,
no notification, nothing on the question that the author or anyone else can read."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest

from .models import QuestionSave
from .rules import Viewer

LIMIT, PER_SECONDS = 300, 3600


def saved_ids(db: Session, user_id: str, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    return set(db.scalars(select(QuestionSave.question_id).where(
        QuestionSave.user_id == user_id, QuestionSave.question_id.in_(ids))))


def set_saved(db: Session, user_id: str, question_id: str, on: bool) -> bool:
    from agora.modules.moderation.api import allow_action

    from .service import visible_question

    q = visible_question(db, Viewer.load(db, user_id), question_id)  # 404 for what the member may not see
    if not allow_action(db, user_id, "questions.save", LIMIT, PER_SECONDS):
        raise BadRequest("slow down: too many actions in a short time, try again later")
    row = db.scalar(select(QuestionSave).where(QuestionSave.question_id == q.id, QuestionSave.user_id == user_id))
    if on and row is None:
        db.add(QuestionSave(question_id=q.id, user_id=user_id))
    elif not on and row is not None:
        db.delete(row)
    db.flush()
    return on
