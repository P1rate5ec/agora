"""What a deleted member leaves in the shared core tables: the event log and the side-effect outbox.

Events carry ids only and expire (AGORA_EVENT_RETENTION_DAYS). Two things would outlive that: "this member passed the
age check", which is kept for as long as the account exists, and unfinished chat work whose payload still holds the
member's words."""
from __future__ import annotations

import json

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.models import EventLog

KEPT_WITH_ACCOUNT = "user.age_checked"


def forget(db: Session, user_id: str) -> None:
    db.execute(delete(EventLog).where(EventLog.type == KEPT_WITH_ACCOUNT,
                                      EventLog.payload["user_id"].as_string() == user_id)
               .execution_options(synchronize_session=False))
    with_text = list(sideeffects._scrub)  # kinds whose payload is emptied when done, because it holds message text
    rows = db.scalars(select(sideeffects.SideEffect).where(sideeffects.SideEffect.kind.in_(with_text),
                                                           sideeffects.SideEffect.status != "done"))
    for row in rows:
        if user_id in json.dumps(row.payload or {}):
            row.payload, row.status, row.last_error = {}, "dead", "account deleted"
    db.flush()
