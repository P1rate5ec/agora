"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import Lab, Message, Thread


def _talk(db: Session, t: Any) -> dict[str, Any]:
    from sqlalchemy import select

    out: dict[str, Any] = {"answers": t.answers}
    for i, m in enumerate(db.scalars(select(Message).where(Message.thread_id == t.id).order_by(Message.created_at).limit(200)), 1):
        out[f"{i}. {'answers' if m.author_pid == t.member_pid else 'asks'}"] = m.body
    return out


def _writer(db: Session, m: Any) -> str | None:
    t = db.get(Thread, m.thread_id)
    if t is None:
        return None
    return t.member_id if m.author_pid == t.member_pid else t.candidate_id


def _end(db: Session, t: Any, reason: str) -> None:
    t.status = "closed"


def _hide(db: Session, lab: Any, reason: str) -> None:
    lab.hidden = True


SURFACES = [
    Surface("lab", "Lab", Lab, text=("name", "institution", "institution_domain"), hide=_hide, keep=("hidden",)),
    Surface("thread", "References conversation", Thread, text=("answers",), read=_talk, author=lambda db, t: None, anonymous=True,
            aliases=("labrefs_thread",), hide=_end, keep=("status",),
            other={"candidate_persona": "a one-off pen name", "member_persona": "a one-off pen name"}),
    Surface("message", "Message about a lab", Message, text=("body",), author=_writer, anonymous=True,
            within=("thread", "thread_id")),
]
NOT_SHOWN = {"labrefs_inquiries": "the name in it is made by Agora"}
