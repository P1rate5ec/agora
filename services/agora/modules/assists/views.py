"""What each person is shown: the two sides of a thank-you, and the public block on a profile."""
from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import rules, safety
from .models import Assist

FORMER = "A member"
RECENT = 5


def _iso(value: Any) -> str | None:
    return value.isoformat() if value else None


def to_dict(a: Assist) -> dict[str, Any]:
    """The full row: for api.py callers and the two parties' own export. Not for other members."""
    return {"id": a.id, "giver_id": a.giver_id, "receiver_id": a.receiver_id, "text": a.text, "help_kind": a.help_kind,
            "context_kind": a.context_kind, "context_id": a.context_id, "link": a.link, "status": a.status,
            "visible": a.visible, "same_group": a.same_group, "reciprocal": a.reciprocal, "weight": a.weight,
            "giver_fields": a.giver_fields, "created_at": _iso(a.created_at), "accepted_at": _iso(a.accepted_at),
            "seal_id": a.seal_id, "sha256": a.sha256}


def party(a: Assist, viewer_id: str, names: dict[str, dict]) -> dict[str, Any]:
    """One row for its giver or receiver. Only the receiver learns whether they show it (`visible`)."""
    out = {k: v for k, v in to_dict(a).items()
           if k not in ("visible", "same_group", "reciprocal", "weight", "giver_fields")}
    for side in ("giver", "receiver"):
        card = names.get(getattr(a, f"{side}_id"))
        out[f"{side}_name"] = (card or {}).get("display_name") or FORMER
    out["edited"] = a.edits > 0
    if viewer_id == a.receiver_id:
        out["visible"] = a.visible
    elif a.status == "pending":
        out["edits_left"] = max(rules.MAX_EDITS - a.edits, 0)
    return out


def one(db: Session, a: Assist, viewer_id: str) -> dict[str, Any]:
    return party(a, viewer_id, safety.cards(db, {a.giver_id, a.receiver_id}, viewer_id))


def box(db: Session, user_id: str, side: str, limit: int, offset: int) -> list[dict[str, Any]]:
    """The "received" or "given" list, newest first. People blocked either way (or no longer reachable) are left out;
    in "received" so are withdrawn rows and unanswered ones from people the receiver muted or restricted."""
    mine, other = (Assist.receiver_id, Assist.giver_id) if side == "received" else (Assist.giver_id, Assist.receiver_id)
    others = set(db.scalars(select(other).where(mine == user_id).distinct()))
    shown = safety.reachable(db, others) - safety.blocked(db, user_id)
    q = select(Assist).where(mine == user_id, other.in_(shown))
    if side == "received":
        q = q.where(Assist.status != "withdrawn")
        quiet = safety.quieted(db, user_id)
        if quiet:
            q = q.where(~(Assist.giver_id.in_(quiet) & (Assist.status == "pending")))
    rows = db.scalars(q.order_by(Assist.created_at.desc(), Assist.id.desc()).limit(limit).offset(offset)).all()
    names = safety.cards(db, {i for r in rows for i in (r.giver_id, r.receiver_id)}, user_id)
    return [party(r, user_id, names) for r in rows]


def shown_on_profile(db: Session, owner_id: str, viewer_id: str | None) -> list[Assist]:
    """Accepted rows the owner chose to show, as `viewer_id` may see them: the giver is still reachable, not blocked
    with the owner and not blocked with the viewer. For private kinds the viewer's blocks are ignored, else blocking
    someone and watching the count would tell the viewer who the unnamed giver was."""
    rows = db.scalars(select(Assist).where(Assist.receiver_id == owner_id, Assist.status == "accepted",
                                           Assist.visible.is_(True))
                      .order_by(Assist.created_at.desc(), Assist.id.desc())).all()
    ok = safety.reachable(db, {r.giver_id for r in rows}) - safety.blocked(db, owner_id)
    hidden = safety.blocked(db, viewer_id) if viewer_id and viewer_id != owner_id else set()
    return [r for r in rows if r.giver_id in ok and (r.context_kind in rules.PRIVATE_KINDS or r.giver_id not in hidden)]


def public(a: Assist, names: dict[str, dict]) -> dict[str, Any]:
    private = a.context_kind in rules.PRIVATE_KINDS
    card = {} if private else names.get(a.giver_id) or {}
    return {"id": a.id, "receiver_id": a.receiver_id, "giver_id": None if private else a.giver_id,
            "giver_name": card.get("display_name") or FORMER, "giver_fields": card.get("fields") or [],
            "text": a.text, "help_kind": "other" if private else a.help_kind,
            "context_kind": "other" if private else a.context_kind, "link": a.link,
            "created_at": _iso(a.created_at), "accepted_at": _iso(a.accepted_at), "can_verify": not private}


def summary(db: Session, owner_id: str, viewer_id: str | None = None, limit: int = RECENT,
            offset: int = 0) -> dict[str, Any]:
    """The profile block: a count, what kind of help, which fields it came from, and a page of the thank-yous.
    No score and no ranking."""
    rows = shown_on_profile(db, owner_id, viewer_id)
    names = safety.cards(db, {r.giver_id for r in rows if r.context_kind not in rules.PRIVATE_KINDS},
                         viewer_id or owner_id)
    items = [public(r, names) for r in rows]
    by_field: Counter[str] = Counter(f for i in items for f in i["giver_fields"])
    return {"user_id": owner_id, "count": len(items), "by_kind": dict(Counter(i["help_kind"] for i in items)),
            "by_giver_field": dict(by_field), "recent": items[offset:offset + limit],
            "note": "Assists are thank-yous, not a score. No ranking exists."}
