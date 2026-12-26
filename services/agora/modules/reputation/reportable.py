"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import ReputationAward


def _hide(db: Session, a: Any, reason: str) -> None:
    a.visible = False


SURFACES = [Surface("award", "Award note", ReputationAward, text=("note",), author="giver_id", hide=_hide, keep=("visible",))]
NOT_SHOWN = {"reputation_credits": "counts, with a reason written by Agora or by staff", "reputation_items": "ids"}
