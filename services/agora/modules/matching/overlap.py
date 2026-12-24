"""What two people both list, named on match cards by default.

A profile field at the level "matches" is for connections, so somebody a member is only suggested to saw a card that
said "Similar research profile" and nothing else. With this setting on (the default for adults), the reasons on a card
may also name the fields, methods and topics that BOTH people list on their profiles. Nothing else of the profile is
shown: not what only the other person lists, not that there is more, no other field.

Rules (each one fails closed):
- the other person's setting is on, and they are not a younger member (off for them, and not offered);
- they put the item on their profile themselves (labels taken from imported papers do not count), at the level
  "public" or "matches". What they keep for followers or for themselves is never named;
- the item is in Agora's own list of fields, methods and topics (profile taxonomy). A member's own words, which can give
  an unpublished project away, are never named, because the last rule can be used to guess:
- the viewer lists the same item on their own profile. So somebody can learn that a member lists a standard item by
  adding it to their own profile.

It adds only to the reasons (`why`, `evidence`, shared methods and topics). It does not count as "the viewer may see
something of this person", so it never opens the co-author rules of network.py, and it is not in the card's headline.

`AGORA_MATCHING_OVERLAP=off` turns it off for everybody and takes the setting away.
"""
from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.errors import NotFound

from . import deps, switches
from .models import Fingerprint, OverlapChoice

OVERLAP_ENV = "AGORA_MATCHING_OVERLAP"
FIELDS = ("fields", "methods", "topics")


class OverlapIn(BaseModel):
    shown: bool


def enabled() -> bool:
    return switches.on(OVERLAP_ENV, default=True)


def _norm(values: object) -> set[str]:
    return {" ".join(str(v).lower().split()) for v in values} - {""} if isinstance(values, list) else set()


def shared(db: Session, viewer: Fingerprint, others: Iterable[Fingerprint]) -> dict[str, dict[str, list[str]]]:
    """{user_id: {field: items both list}} for the people whose overlap the viewer may be told; the rest are left out."""
    ids = {o.user_id for o in others} - {viewer.user_id}
    if not ids or not enabled():
        return {}
    mine = deps.matchable_profile(db, viewer.user_id) or {}
    own = {f: _norm(mine.get(f)) for f in FIELDS}
    if not any(own.values()):
        return {}
    ids -= set(db.execute(select(OverlapChoice.user_id).where(
        OverlapChoice.user_id.in_(ids), OverlapChoice.shown.is_(False))).scalars())
    out: dict[str, dict[str, list[str]]] = {}
    for uid, listed in deps.overlap_profiles(db, ids).items():
        both = {f: sorted(own[f] & _norm(listed.get(f))) for f in FIELDS}
        if any(both.values()):
            out[uid] = both
    return out


def added_to(visible: dict | None, common: dict[str, list[str]] | None) -> dict | None:
    """`visible` (the other's profile as the viewer may see it) with the shared items added, for the reasons only."""
    if not common:
        return visible
    out = dict(visible or {})
    for f, items in common.items():
        have = list(out.get(f) or [])
        out[f] = have + [x for x in items if x not in _norm(have)]
    return out


def view(db: Session, user_id: str) -> dict:
    """The member's own choice (only ever returned to the member)."""
    if not enabled() or deps.is_minor(db, user_id):
        return {"enabled": False}
    row = db.execute(select(OverlapChoice).where(OverlapChoice.user_id == user_id)).scalar_one_or_none()
    return {"enabled": True, "shown": row is None or row.shown}


def save(db: Session, user_id: str, shown: bool) -> dict:
    if not view(db, user_id)["enabled"]:
        raise NotFound("not available")
    row = db.execute(select(OverlapChoice).where(OverlapChoice.user_id == user_id)).scalar_one_or_none()
    if row is None:
        row = OverlapChoice(user_id=user_id)
        db.add(row)
    row.shown = shown
    db.flush()
    return view(db, user_id)


def export_for(db: Session, user_id: str) -> bool | None:
    """The stored choice; None: never changed."""
    return db.execute(select(OverlapChoice.shown).where(OverlapChoice.user_id == user_id)).scalar_one_or_none()


def delete_for(db: Session, user_id: str) -> None:
    db.execute(delete(OverlapChoice).where(OverlapChoice.user_id == user_id))
