"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import ClubPaper, JournalClub, PaperRoom


def _summary_writer(db: Session, r: Any) -> str | None:
    return r.member_summary_by or r.created_by


SURFACES = [
    Surface("room", "Paper room", PaperRoom, text=("title", "abstract", "summary", "member_summary", "questions", "links", "url"),
            wipe=("summary", "member_summary", "questions", "links"),
            stays={"title": "from the paper", "abstract": "from the paper", "url": "from the paper"}, author=_summary_writer,
            other={"key": "a reference", "doi": "a reference", "authors": "from the paper", "references": "from the paper"}),
    Surface("club", "Reading club", JournalClub, text=("name",), other={"burden": "numbers",
                   "timezone": "from a list"}),
    Surface("paper", "Paper proposed to a club", ClubPaper, text=("title", "url", "meta"), wipe=("title", "url"), stays={"meta": "from the paper"}, author="proposed_by",
            other={"key": "a reference"}),
]
NOT_SHOWN = {"paperrooms_sessions": "times and ids"}
