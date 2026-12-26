"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface, Waiting

from .models import Adviser, EarReport, Thanks


def _asker(db: Session, t: Any) -> str | None:
    from .models import Conversation

    c = db.get(Conversation, t.conversation_id)
    return c.requester_id if c is not None else None


def _read(db: Session, t: Any) -> dict[str, Any]:
    from . import crypto

    return {"thanks": crypto.dec_or_note(t.text_enc)}


def _off_the_profile(db: Session, t: Any, reason: str) -> None:
    t.profile_state = "removed"


SURFACES = [
    Surface("adviser", "Outside Ear adviser", Adviser, text=("topics",), author="user_id", anonymous=True,
            within=("thanks", "user_id", "adviser_id")),
    Surface("thanks", "Outside Ear thank-you", Thanks, text=("text_enc",), read=_read, author=_asker, anonymous=True,
            hide=_off_the_profile, keep=("profile_state",)),
]
_OWN = "reported from the conversation itself; staff open it under Feature queues, Outside Ear, without seeing names"
NOT_SHOWN = {"outsideear_requests": _OWN, "outsideear_conversations": _OWN, "outsideear_messages": _OWN, "outsideear_reports": _OWN}
WAITING = [Waiting("Outside Ear reports", EarReport, lambda: [EarReport.status == "open"])]
