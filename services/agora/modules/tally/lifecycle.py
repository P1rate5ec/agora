"""What happens here when an account is deleted or banned, and when a group closes, empties or turns AI off."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, tuple_, update
from sqlalchemy.orm import Session

from agora.core import groups as core_groups

from . import rules, service
from .models import (
    TallyDelivery,
    TallyGroupIndex,
    TallyGroupSettings,
    TallyNote,
    TallyQuestion,
    TallyResponder,
)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """The member's questions with the tally as they see it, and the notes they wrote. Answers are not here: nothing
    links an answer to a person."""
    qs = db.execute(select(TallyQuestion).where(TallyQuestion.asker_id == user_id).order_by(TallyQuestion.created_at)).scalars()
    ns = db.execute(select(TallyNote).where(TallyNote.created_by == user_id).order_by(TallyNote.created_at)).scalars()
    return {"questions": [service.view(q) for q in qs],
            "notes": [{"id": n.id, "group_id": n.group_id, "text": n.text, "ai_ok": n.ai_ok,
                       "created_at": rules.aware(n.created_at).isoformat()} for n in ns]}


def delete_user_data(db: Session, user_id: str) -> None:
    service.erase(db, list(db.execute(select(TallyQuestion.id).where(TallyQuestion.asker_id == user_id)).scalars()))
    db.execute(delete(TallyNote).where(TallyNote.created_by == user_id))
    open_ids = db.execute(select(TallyResponder.question_id).distinct()).scalars().all()
    for i in range(0, len(open_ids), 500):
        keys = [(q, rules.person_key(q, user_id)) for q in open_ids[i:i + 500]]
        db.execute(delete(TallyResponder).where(tuple_(TallyResponder.question_id, TallyResponder.person_key).in_(keys))
                   .execution_options(synchronize_session=False))
    db.flush()


def end_questions_of(db: Session, user_id: str) -> None:
    """A banned member's open questions stop reaching anyone."""
    for qid in db.execute(select(TallyQuestion.id).where(TallyQuestion.asker_id == user_id,
                                                         TallyQuestion.status == "open")).scalars().all():
        q = rules.lock_question(db, qid)
        if q is not None and q.status == "open":
            service.end(db, q)


def group_closed(db: Session, group_id: str) -> None:
    db.execute(delete(TallyDelivery).where(TallyDelivery.group_id == group_id, TallyDelivery.status.in_(rules.UNDECIDED)))
    db.execute(delete(TallyGroupIndex).where(TallyGroupIndex.group_id == group_id))
    db.flush()


def member_left(db: Session, group_id: str) -> None:
    """The last person left: nobody can read or answer any more, so nothing of the group is kept."""
    if core_groups.member_ids(db, group_id, humans_only=True):
        return
    for model in (TallyDelivery, TallyNote, TallyGroupIndex, TallyGroupSettings):
        db.execute(delete(model).where(model.group_id == group_id))
    db.flush()


def ai_turned_off(db: Session, group_id: str) -> None:
    db.execute(update(TallyDelivery).where(TallyDelivery.group_id == group_id).values(ai_draft=None))
