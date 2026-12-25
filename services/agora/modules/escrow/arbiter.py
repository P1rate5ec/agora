"""The named arbiter of a deal. Re-exported by dealcard.py.

The arbiter is chosen before funding, must have no detectable ties to either side, accepts the role before the
deal can be funded, and can only do three things: pay the seller, refund the buyer, or split (basis points).
Funds can only ever go back to the buyer or to the seller (minus the platform fee): see `ARBITER_OUTCOMES` and
`decide`, which accepts nothing else.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import bitcoin, compliance, money
from .base import _expect, _notify, get_deal, locked, person_ok, record, role_of, tell
from .keys import refresh_address
from .models import EscrowDeal, EscrowDispute, EscrowEvent
from .payout import lock_deal

ARBITER_OUTCOMES = frozenset({"pay_seller", "refund_buyer", "split"})
TIED = "this person has a tie to one side of the deal (or cannot take the role), so choose someone else"


def _card(deal: EscrowDeal) -> dict[str, Any]:
    return dict((deal.meta or {}).get("card") or {})


def _groups_of(db: Session, user_id: str) -> set[str]:
    from agora.core.models import GroupMember

    return set(db.execute(select(GroupMember.group_id).where(GroupMember.user_id == user_id)).scalars())


def conflicts(db: Session, deal: EscrowDeal, arbiter_id: str) -> list[str]:
    """Detectable ties between a candidate arbiter and either side. Empty list = arm's length (as far as we see)."""
    parties = [p for p in (deal.buyer_id, deal.seller_id) if p]
    out: list[str] = []
    if arbiter_id in parties or arbiter_id == deal.created_by:
        return ["is a party to the deal"]
    try:
        from agora.modules.moderation import api as moderation

        if any(moderation.is_blocked(db, arbiter_id, p) for p in parties):
            out.append("blocked relationship with a party")
    except ImportError:  # the block check cannot run: not eligible, rather than ignoring blocks
        out.append("the safety check is unavailable")
    try:
        from agora.modules.requests import api as requests_api

        if any(requests_api.are_connected(db, arbiter_id, p) for p in parties):
            out.append("connected to a party")
    except ImportError:
        pass
    mine = _groups_of(db, arbiter_id)
    theirs = set().union(*(_groups_of(db, p) for p in parties)) | ({deal.buyer_group_id} - {None})
    if mine & theirs:
        out.append("shares a group with a party")
    # words the reason for members who opted out; fails closed
    from agora.modules.matching import api as matching

    tie = matching.coauthor_conflict(db, arbiter_id, parties, "a party")
    return [*out, tie] if tie else out


def new_tie(db: Session, deal: EscrowDeal, arbiter_id: str) -> str | None:
    """A tie that came up after the arbiter accepted and that they had a hand in. (A block or a group a party joined
    does not count: a side that fears the ruling could make one.)"""
    if role_of(db, deal, arbiter_id) is not None:
        return "is now part of the deal"
    try:
        from agora.modules.requests import api as requests_api

        if any(requests_api.are_connected(db, arbiter_id, p) for p in (deal.buyer_id, deal.seller_id) if p):
            return "is now connected to one side"
    except ImportError:
        pass
    return None


def expertise_ok(db: Session, deal: EscrowDeal, arbiter_id: str) -> bool | None:
    """True/False when the card names required expertise and matching can tell; None when unverifiable."""
    need = {e.lower() for e in _card(deal).get("expertise", [])}
    if not need:
        return None
    try:
        from agora.modules.matching import api as matching

        have = {f.lower() for f in matching.fields_of(db, arbiter_id)}
    except ImportError:
        return None
    return bool(need & have)


def nominate_arbiter(db: Session, deal_id: str, user_id: str, arbiter_id: str) -> EscrowDeal:
    from . import terms

    deal, _role = locked(db, deal_id, user_id)
    _expect(deal, "draft", "proposed", "accepted")
    arb = arbiter_of(deal) or {}
    if arb.get("user_id") == arbiter_id and arb.get("status") in ("nominated", "accepted"):
        return deal
    if arbiter_id in (deal.buyer_id, deal.seller_id, user_id):
        raise BadRequest("this arbiter is not at arm's length: is a party to the deal")
    # one neutral answer for every other reason: the exact tie (who is connected to, blocked by or in a group with
    # whom) is the candidate's and the other side's private business
    if not person_ok(db, arbiter_id) or conflicts(db, deal, arbiter_id):
        raise BadRequest(TIED)
    if expertise_ok(db, deal, arbiter_id) is False:
        raise BadRequest("this arbiter does not have the expertise named on the deal card")
    since = utcnow() - timedelta(days=1)
    asked = db.scalar(select(func.count()).select_from(EscrowEvent).where(
        EscrowEvent.actor_id == user_id, EscrowEvent.action == "arbiter_nominated", EscrowEvent.created_at >= since))
    if (asked or 0) >= compliance.get_config().max_proposals_per_day:
        raise Conflict("you named many arbiters today; try again tomorrow")
    terms.reopen(db, deal, user_id, "arbiter_changed")  # a new arbiter changes the terms: both sides sign again
    deal.arbiter_id = arbiter_id  # indexed lookup for arbiter_deal_ids (audit M4)
    deal.meta = {**(deal.meta or {}), "arbiter": {"user_id": arbiter_id, "status": "nominated",
                                                  "nominated_by": user_id, "pubkey": None}}
    refresh_address(deal)
    record(db, deal, user_id, "arbiter_nominated", None, arbiter_id=arbiter_id)
    _notify(db, arbiter_id, "escrow_arbiter_nominated", "You were named arbiter on a deal", deal)
    if deal.state != "draft":
        tell(db, deal, ("buyer", "seller"), "escrow_terms_changed", "A deal has a new arbiter", but=user_id)
    return deal


def arbiter_of(deal: EscrowDeal) -> dict[str, Any] | None:
    return (deal.meta or {}).get("arbiter")


def require_arbiter(deal: EscrowDeal, user_id: str, accepted: bool = True) -> dict[str, Any]:
    arb = arbiter_of(deal)
    if not arb or arb.get("user_id") != user_id:
        raise NotFound("deal not found")
    if accepted and arb.get("status") != "accepted":
        raise Conflict("the arbiter has not accepted the role")
    return arb


def respond_arbiter(db: Session, deal_id: str, user_id: str, accept: bool, pubkey: str | None = None) -> EscrowDeal:
    from . import terms

    require_arbiter(get_deal(db, deal_id), user_id, accepted=False)
    deal = lock_deal(db, deal_id)
    arb = require_arbiter(deal, user_id, accepted=False)
    if (arb["status"] == "accepted" and accept) or (arb["status"] == "declined" and not accept):
        return deal
    if arb["status"] == "declined":
        raise NotFound("deal not found")
    if not accept:
        return _decline(db, deal, arb, user_id)
    _expect(deal, "draft", "proposed", "accepted")  # never after funding
    if not person_ok(db, user_id):
        raise Conflict("an arbiter must be an active member who is 18 or older")
    ties = conflicts(db, deal, user_id)
    if ties:
        raise Conflict("ties to a party were detected: " + "; ".join(t for t in ties if "blocked" not in t)
                       if any("blocked" not in t for t in ties) else "you cannot take this role")
    key = None
    if deal.rail == "crypto" and (deal.meta or {}).get("key_mode") == "arbiter":
        if not pubkey:
            raise BadRequest("the arbiter must register a public key from their own wallet")
        try:
            key = bitcoin.validate_pubkey(pubkey).hex()
        except bitcoin.InvalidKey as exc:
            raise BadRequest(str(exc)) from exc
        if key in {deal.buyer_pubkey, deal.seller_pubkey}:
            raise BadRequest("each party must use a distinct key")
        terms.require_not_paying(deal)
    deal.meta = {**deal.meta, "arbiter": {**arb, "status": "accepted", "pubkey": key,
                                          "accepted_at": utcnow().isoformat()}}
    refresh_address(deal)
    record(db, deal, user_id, "arbiter_accepted", None)
    tell(db, deal, ("buyer", "seller"), "escrow_arbiter_accepted", "The arbiter accepted the role", but=user_id)
    return deal


def _decline(db: Session, deal: EscrowDeal, arb: dict[str, Any], user_id: str | None) -> EscrowDeal:
    """Before funding: the terms open again so the sides can name someone else. After funding (cards): the arbiter
    steps down and staff decide a dispute. Not on the Bitcoin rail, where their key is part of the address."""
    from . import terms

    if deal.state in ("draft", "proposed", "accepted"):
        terms.reopen(db, deal, user_id, "arbiter_declined")
        deal.arbiter_id = None
    else:
        _expect(deal, "funded", "in_progress", "disputed")
        if deal.rail == "crypto":
            raise Conflict("your key is part of this deal's address; you cannot step down any more")
    deal.meta = {**deal.meta, "arbiter": {**arb, "status": "declined"}}
    record(db, deal, user_id, "arbiter_declined", None)
    tell(db, deal, ("buyer", "seller"), "escrow_arbiter_declined", "The arbiter will not act on a deal", but=user_id)
    return deal


def outcome_to_bps(outcome: str, buyer_bps: int | None = None) -> dict[str, int]:
    """The ONLY decisions an arbiter can make. Anything else is refused."""
    if outcome not in ARBITER_OUTCOMES:
        raise BadRequest("an arbiter can only pay the seller, refund the buyer, or split")
    if outcome == "pay_seller":
        return {"buyer_bps": 0, "seller_bps": money.BPS}
    if outcome == "refund_buyer":
        return {"buyer_bps": money.BPS, "seller_bps": 0}
    if buyer_bps is None or not 0 <= int(buyer_bps) <= money.BPS:
        raise BadRequest("a split needs buyer_bps within 0..10000")
    return {"buyer_bps": int(buyer_bps), "seller_bps": money.BPS - int(buyer_bps)}


def decide(db: Session, deal_id: str, user_id: str, outcome: str, buyer_bps: int | None = None) -> dict:
    """Arbiter ruling on a disputed deal: whether the deliverable met the written check. Money goes only to the
    buyer (refund to the original payment / multisig output) or the seller (connected account / output)."""
    from .disputes import claim_decision
    from .settlement import apply_resolution

    require_arbiter(get_deal(db, deal_id), user_id)
    split = outcome_to_bps(outcome, buyer_bps)
    deal = lock_deal(db, deal_id)
    require_arbiter(deal, user_id)
    if deal.state != "disputed" or not deal.dispute_id:
        raise Conflict("the arbiter decides only on a disputed deal")
    if not person_ok(db, user_id) or new_tie(db, deal, user_id):
        raise Conflict("you have a tie to one side now, so you cannot decide this dispute; Agora staff will")
    d = db.get(EscrowDispute, deal.dispute_id)
    if d is not None:
        claim_decision(db, d, {**split, "outcome": outcome, "by": "arbiter"})
    return apply_resolution(db, deal.dispute_id, split, actor=user_id)
