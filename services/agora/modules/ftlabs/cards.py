"""Dataset and model cards: short, versioned notes both sides can write (what it is for, limits, how it was made)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.errors import BadRequest, Conflict

from .common import ENDED, lock, record
from .models import Card, Engagement

MAX_VERSIONS = 50


def add_card(db: Session, p: Principal, e: Engagement, kind: str, content: dict) -> Card:
    if kind not in ("dataset", "model"):
        raise BadRequest("kind must be dataset or model")
    clean = {str(k).strip()[:80]: str(v).strip()[:4000] for k, v in list(content.items())[:20] if str(v).strip()}
    if not clean:
        raise BadRequest("The card is empty.")
    e = lock(db, e)
    if e.status in ENDED:
        raise Conflict("This engagement is finished, so it can no longer be changed.")
    prev = db.execute(select(func.max(Card.version)).where(Card.engagement_id == e.id, Card.kind == kind)).scalar() or 0
    if prev >= MAX_VERSIONS:
        raise Conflict(f"A card can have {MAX_VERSIONS} versions.")
    c = Card(engagement_id=e.id, kind=kind, version=prev + 1, content=clean, author_id=p.user_id)
    db.add(c)
    db.flush()
    record(db, e, f"{kind}_card", p.user_id)
    return c
