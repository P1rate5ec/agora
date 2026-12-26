"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import NMCircle, NMReport


def _remove(db: Session, r: Any, reason: str) -> None:
    r.status = "removed"


SURFACES = [
    Surface("test", "Near-miss test", NMReport, author="filed_by", anonymous=True, hide=_remove, keep=("status",),
            text=("title", "asked", "did_wrong", "why_mattered", "environment", "test"),
            other={"checklist": "yes or no answers", "redactions": "counts", "audience": "who may see it"}),
    Surface("circle", "Near-miss circle", NMCircle, text=("name",), other={"group_ids": "ids"}),
]
