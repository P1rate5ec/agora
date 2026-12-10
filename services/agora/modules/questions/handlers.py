"""Event subscriptions (erase a deleted member's questions, answers, votes, follows and community rows) and what
the events this module publishes may store."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import register_persisted_fields, subscribe

from . import api

# Radiants (karma) hears these in process with the full payload. What is stored or sent on never says who voted.
register_persisted_fields("questions.vote_changed", ("target_kind", "target_id", "question_id", "author_id", "value",
                                                     "previous", "anonymous", "group_id", "community"))
register_persisted_fields("questions.status_changed", ("target_kind", "target_id", "status", "removed_by"))


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        api.delete_user_data(db, str(uid))
