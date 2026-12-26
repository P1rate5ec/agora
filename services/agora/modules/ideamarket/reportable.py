"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import Idea, IdeaMatch, IdeaScore


def _read(db: Session, idea: Any) -> dict[str, Any]:
    from agora.core.crypto import open_secret

    try:
        full = open_secret(idea.full_text_enc)
    except Exception:  # noqa: BLE001 - staff see the open part all the same
        full = "(the full text cannot be opened)"
    return {"title": idea.title, "teaser": idea.teaser, "full text": full, "fields": idea.fields}


def _off_the_market(db: Session, idea: Any, reason: str) -> None:
    idea.status = "withdrawn"


SURFACES = [
    Surface("idea", "Idea", Idea, text=("title", "teaser", "fields"), read=_read, author="owner_id", aliases=("ideamarket",),
            hide=_off_the_market, keep=("status",), other={"terms": "numbers and choices", "prior_art": "found by Agora"}),
    Surface("pitch", "Pitch for an idea", IdeaMatch, text=("pitch",), author="builder_id",
            other={"terms": "numbers and choices", "agreement": "made by Agora from the terms, kept as signed",
                   "overlap": "answers from a fixed list"}),
    Surface("score", "Expert note on an idea", IdeaScore, text=("note",), author="expert_id",
            within=("idea", "idea_id")),
]
