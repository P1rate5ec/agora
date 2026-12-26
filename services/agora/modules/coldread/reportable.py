"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import CRAssignment, CRReading, CRSubmission


def _reader(db: Session, r: Any) -> str | None:
    a = db.get(CRAssignment, r.assignment_id) if r.assignment_id else None
    return a.reader_id if a is not None else None


SURFACES = [
    Surface("submission", "Abstract for a cold read", CRSubmission, author="author_id",
            text=("title", "abstract", "target_field", "comparison")),
    Surface("reading", "Cold reading", CRReading, text=("understood",), wipe=("understood",), author=_reader, anonymous=True),
]
