"""Functions other modules may call."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import matches, service
from .models import AnomalyEntry, AnomalyMatch


def find_matches(db: Session, now: datetime | None = None) -> int:
    """The daily matching job (agora.jobs). Returns the number of new matches."""
    return matches.find_matches(db, now)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """`sealed_text` is the exact text behind `sha256`, for proving when it was logged (entries kept as words only)."""
    entries = db.execute(select(AnomalyEntry).where(AnomalyEntry.creator_id == user_id,
                                                    AnomalyEntry.status == "active")).scalars().all()
    rows = db.execute(select(AnomalyMatch).where(or_(AnomalyMatch.user_a == user_id, AnomalyMatch.user_b == user_id))).scalars().all()
    return {"entries": [{**service.entry_dict(db, e, user_id), "signature": e.signature, "embedded_by": e.embedder,
                         "sealed_text": None if e.mode == "hash_only" else service.sealed_text(
                             user_id, {k: getattr(e, k) for k in service.DESCRIPTOR}, e.free_text)} for e in entries],
            "matches": [matches.view(db, m, user_id) for m in rows]}


def delete_user_data(db: Session, user_id: str) -> None:
    """Entries are emptied and unlinked, matches end, no user id stays behind. Seals keep only bare hashes."""
    for e in db.execute(select(AnomalyEntry).where(AnomalyEntry.creator_id == user_id)).scalars().all():
        if e.status == "active":
            service.delete(db, e)
        e.creator_id = "deleted"
    for m in db.execute(select(AnomalyMatch).where(or_(AnomalyMatch.user_a == user_id, AnomalyMatch.user_b == user_id))).scalars().all():
        if m.status == "connected":
            m.status = "closed"
        if m.user_a == user_id:
            m.user_a = "deleted"
        if m.user_b == user_id:
            m.user_b = "deleted"
    db.flush()
