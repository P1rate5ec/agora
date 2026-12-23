"""The opt-out from being recognised by co-authors.

A member can sign in with ORCID and still use an account name their co-authors would not know. Without this setting
the network ranker links that account to their publication record: "you share 2 co-authors", the shelf labels
`periphery_contact` and `known_colleague`, and the "people you already publish with" list.

Default: recognised, exactly as the rules in network.py and colleagues.py allow. A member who opts out is treated,
for every other member, like a stranger with the same text and no known author identity:
- nobody is told that they share a co-author with this member, or that they publish together, in either direction;
- no co-author signal about them counts in any order, so a place in a list says nothing either;
- their co-author keys are erased from the fingerprint and from the co-author index, and the co-author number is set
  to 0 in stored outcomes. `fingerprint.refresh` and `coauthor_index.rebuild` never write them again.
It works both ways: their own suggestions use the classic ranking without co-authors and their own "people you
already publish with" list is empty.

They are not hidden from their co-authors' suggestions: on a small server a gap in the list would give them away more
surely than an ordinary text match does. What this cannot hide: their works still shape the text similarity (as for
everybody), so someone who wrote the same papers will tend to see them as similar.

Switch: `AGORA_MATCHING_RECOGNITION=on` offers the setting to members (OFF by default). A stored opt-out is honoured
whatever the switch says, and the member can always undo it.
"""
from __future__ import annotations

import os

from pydantic import BaseModel
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from agora.core.errors import NotFound

from .models import CoauthorKey, Fingerprint, Outcome, Recognition

RECOGNITION_ENV = "AGORA_MATCHING_RECOGNITION"


class CoauthorRecognitionIn(BaseModel):
    recognised: bool


def enabled() -> bool:
    return os.environ.get(RECOGNITION_ENV, "off").strip().lower() in {"on", "1", "true", "yes"}


def opted_out_ids(db: Session) -> set[str]:
    """Every member who opted out (one small query; empty until someone does)."""
    return set(db.execute(select(Recognition.user_id).where(Recognition.recognised.is_(False))).scalars())


def opted_out(db: Session, *user_ids: str) -> bool:
    """Has any of these members opted out? (A fact about a pair is hidden when either side has.)"""
    return db.execute(select(Recognition.id).where(
        Recognition.user_id.in_(user_ids), Recognition.recognised.is_(False)).limit(1)).first() is not None


def without_coauthors(feats: dict) -> dict:
    return {**feats, "coauthors": 0.0, "_n_coauthors": 0}


def view(db: Session, user_id: str) -> dict:
    """The member's own choice (only ever returned to the member)."""
    out = opted_out(db, user_id)
    if not enabled() and not out:
        return {"enabled": False}
    return {"enabled": True, "recognised": not out}


def save(db: Session, user_id: str, recognised: bool) -> dict:
    if not enabled() and not opted_out(db, user_id):
        raise NotFound("not available")
    row = db.execute(select(Recognition).where(Recognition.user_id == user_id)).scalar_one_or_none()
    changed = (row.recognised if row is not None else True) != recognised
    if row is None:
        row = Recognition(user_id=user_id)
        db.add(row)
    row.recognised = recognised
    db.flush()
    if not recognised:
        erase(db, user_id)
    elif changed:
        from .fingerprint import refresh  # lazy: fingerprint imports this module

        refresh(db, user_id)
    return view(db, user_id)


def erase(db: Session, user_id: str) -> None:
    """Remove every stored trace of the member's co-authors. The fingerprint row is written first: a rebuild running
    at the same time either waits for this transaction and then sees the opt-out, or finishes first and is erased."""
    db.execute(update(Fingerprint).where(Fingerprint.user_id == user_id).values(coauthors=[]))
    db.execute(delete(CoauthorKey).where(CoauthorKey.user_id == user_id))
    for row in db.execute(select(Outcome).where(or_(Outcome.user_id == user_id, Outcome.other_id == user_id))).scalars():
        if (row.features or {}).get("coauthors"):
            row.features = {**row.features, "coauthors": 0.0}
    db.flush()


def delete_for(db: Session, user_id: str) -> None:
    db.execute(delete(Recognition).where(Recognition.user_id == user_id))
