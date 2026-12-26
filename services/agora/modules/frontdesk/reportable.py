"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface, Waiting

from .models import Desk, DeskNote, DeskQuestion


def _close(db: Session, desk: Any, reason: str) -> None:
    desk.status, desk.takedown_reason = "taken_down", reason[:500]


def _stays(db: Session, row: Any) -> None:
    row.report_count = 0


SURFACES = [
    Surface("desk", "Paper desk", Desk, author="owner_id", hide=_close, keep=("status", "takedown_reason"), settle=_stays,
            text=("title", "abstract", "authors", "url", "away_message"),
            other={"doi": "a checked reference", "paper_key": "a checked reference", "slug": "made from the title",
                   "takedown_reason": "written by staff"}),
    Surface("question", "Question at a desk", DeskQuestion, text=("text", "answer", "draft_answer", "citations"),
            author="asker_id", anonymous=True, settle=_stays),
    Surface("note", "Desk note", DeskNote, text=("title", "body"),
            within=("desk", "desk_id")),
]
WAITING = [Waiting("Desks waiting for an author check", Desk, lambda: [Desk.status == "pending_verification"])]
