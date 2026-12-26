"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import Question


def _read(db: Session, q: Any) -> dict[str, Any]:
    from .secrets_store import dec

    try:
        return {"question": dec(q.nonce, q.ciphertext, q.id)}
    except Exception:  # noqa: BLE001 - the key is gone: staff see that, not an error
        return {"question": "(this question can no longer be opened)"}


def _pause(db: Session, q: Any, reason: str) -> None:
    q.status = "retired"


SURFACES = [
    Surface("question", "Field Verdict question", Question, text=("field",), read=_read, author="owner_id",
            hide=_pause, keep=("status",)),
]
NOT_SHOWN = {
    "fieldverdict_boards": "worked out from votes", "fieldverdict_collections": "written by Agora for staff",
    "fieldverdict_conflicts": "only the judge sees their own declaration", "fieldverdict_matchups": "ids and a choice",
    "fieldverdict_models": "set by staff",
}
