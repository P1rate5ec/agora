"""Arbiter draw and evidence pack.

Draw (locked design): the system proposes three verified experts with matching expertise and no detectable ties;
each side strikes one; the remaining candidate is nominated (and must still accept). Evidence pack: everything a
card chargeback response needs, produced from the Deal Card and the audit trail.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict

from . import views
from .base import OTHER, _expect, get_deal, locked, person_ok, record, tell
from .models import EscrowDeal

POOL = 30  # how many matching experts the draw picks from at random


def draw_of(deal: EscrowDeal) -> dict[str, Any] | None:
    return (deal.meta or {}).get("arbiter_draw")


def propose_candidates(db: Session, deal_id: str, user_id: str, limit: int = 3) -> list[str]:
    """Three at random out of everyone who fits, so neither side can steer or foresee the result. While a draw is
    open, asking again returns the same three; a new draw needs its arbiter to have declined, or changed terms."""
    from .arbiter import conflicts

    deal, _role = locked(db, deal_id, user_id)
    _expect(deal, "draft", "proposed", "accepted")
    mark = _terms_mark(db, deal)
    old = draw_of(deal)
    arb = (deal.meta or {}).get("arbiter") or {}
    if old and old.get("terms") == mark and not (len(old["struck"]) == 2 and arb.get("status") == "declined"):
        return list(old["candidates"])
    card = (deal.meta or {}).get("card") or {}
    text = " ".join([*card.get("expertise", []), card.get("deliverable", ""), deal.title]).strip()
    out = {deal.buyer_id, deal.seller_id, *((old or {}).get("candidates") or [])} - {None}
    try:
        from agora.modules.matching import api as matching

        people = matching.search_people(db, text, exclude_user_ids=sorted(out), limit=POOL)
    except ImportError as exc:
        raise Conflict("expert search is unavailable; name an arbiter directly") from exc
    pool = [p["user_id"] for p in people if p["user_id"] not in out and person_ok(db, p["user_id"])
            and not conflicts(db, deal, p["user_id"])]
    if len(pool) < limit:
        raise Conflict("not enough arm's-length experts found; name an arbiter directly")
    picks = secrets.SystemRandom().sample(pool, limit)
    deal.meta = {**deal.meta, "arbiter_draw": {"candidates": picks, "struck": {}, "terms": mark}}
    record(db, deal, user_id, "arbiter_draw_proposed", None, candidates=picks)
    return picks


def _terms_mark(db: Session, deal: EscrowDeal) -> str:
    """The terms without the arbiter: naming one must not allow another draw."""
    from .terms import snapshot

    return hashlib.sha256(json.dumps({**snapshot(db, deal), "arbiter_id": None}, sort_keys=True,
                                     default=str).encode()).hexdigest()[:32]


def strike(db: Session, deal_id: str, user_id: str, candidate_id: str) -> dict[str, Any]:
    from .arbiter import nominate_arbiter

    deal, role = locked(db, deal_id, user_id)  # both sides may strike at the same moment
    _expect(deal, "draft", "proposed", "accepted")
    draw = draw_of(deal)
    if not draw:
        raise Conflict("no arbiter draw in progress")
    if draw.get("terms") and draw["terms"] != _terms_mark(db, deal):
        raise Conflict("the terms changed after this draw; draw again")
    struck = dict(draw["struck"])
    if role in struck:
        raise Conflict("you already struck a candidate")
    if candidate_id not in draw["candidates"] or candidate_id in struck.values():
        raise BadRequest("not an available candidate")
    struck[role] = candidate_id
    deal.meta = {**deal.meta, "arbiter_draw": {**draw, "struck": struck}}
    record(db, deal, user_id, "arbiter_struck", None, role=role)
    remaining = [c for c in draw["candidates"] if c not in struck.values()]
    if len(struck) == 2:
        nominate_arbiter(db, deal_id, user_id, remaining[0])
    else:
        tell(db, deal, (OTHER[role],), "escrow_draw", "Your turn: strike one of the drawn arbiters", but=user_id)
    return {"candidates": draw["candidates"], "struck": struck, "remaining": remaining}


def evidence_pack(db: Session, deal_id: str, user_id: str) -> dict[str, Any]:
    """For a card chargeback: terms both signed, deliveries (hashes, seals), checks, approvals, timestamps."""
    from .dealcard import build_card

    card = build_card(db, deal_id, user_id)
    audit = views.audit(db, get_deal(db, deal_id), user_id)
    return {"deal_card": card, "audit_trail": audit,
            "deliveries": [{"milestone_id": m["id"], "condition": m["condition"], "state": m["state"],
                            "evidence": {k: v for k, v in (m["evidence"] or {}).items() if k != "note"}}
                           for m in card["milestones"]],
            "notice": "Generated from Agora's audit trail for submission to the card processor. Not legal advice."}
