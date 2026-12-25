"""Both sides end a paid deal themselves: one offers how to divide what is still open, the other accepts.

This is the way to cancel after funding, to refund by agreement, and the way out of any stuck dispute (a silent
arbiter, a lost key): on the Bitcoin rail the buyer's and the seller's keys are enough. One offer at a time, bound to
the open amount: when a step is paid meanwhile, the offer lapses."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.ids import new_id, utcnow

from . import divide, money
from .base import OTHER, _expect, already_done, locked, record, tell
from .finish import _maybe_finish
from .killswitch import require_payments_open
from .models import EscrowDeal, EscrowDispute

STATES = ("funded", "in_progress", "disputed")


def offer_of(deal: EscrowDeal) -> dict[str, Any] | None:
    return (deal.meta or {}).get("settle_offer")


def _set(deal: EscrowDeal, offer: dict[str, Any] | None) -> None:
    deal.meta = {**(deal.meta or {}), "settle_offer": offer}


def propose_settlement(db: Session, deal_id: str, user_id: str, buyer_bps: int, note: str = "") -> EscrowDeal:
    deal, role = locked(db, deal_id, user_id)
    _expect(deal, *STATES)
    if not 0 <= int(buyer_bps) <= money.BPS:
        raise BadRequest("buyer_bps must be within 0..10000")
    left = divide.open_minor(db, deal)
    if not left:
        raise Conflict("nothing is left to divide: every step is settled or on its way")
    offer = {"id": new_id("offer"), "by": user_id, "by_role": role, "buyer_bps": int(buyer_bps), "open_minor": left,
             "note": note.strip()[:1000], "at": utcnow().isoformat()}
    _set(deal, offer)
    record(db, deal, user_id, "settlement_offered", None, offer_id=offer["id"], buyer_bps=int(buyer_bps), open_minor=left)
    tell(db, deal, (OTHER[role],), "escrow_offer", "The other side offered how to divide the money", but=user_id)
    return deal


def withdraw_settlement(db: Session, deal_id: str, user_id: str) -> EscrowDeal:
    """The side that made the offer takes it back; the other side declines it the same way."""
    deal, role = locked(db, deal_id, user_id)
    offer = offer_of(deal)
    if offer:
        _set(deal, None)
        record(db, deal, user_id, "settlement_withdrawn" if offer["by_role"] == role else "settlement_declined", None,
               offer_id=offer["id"])
        tell(db, deal, (OTHER[role],), "escrow_offer", "An offer to divide the money is off the table", but=user_id)
    return deal


def accept_settlement(db: Session, deal_id: str, user_id: str, offer_id: str) -> EscrowDeal:
    require_payments_open(db)
    deal, role = locked(db, deal_id, user_id)
    if already_done(db, deal.id, f"settlement:{offer_id}"):
        return deal
    _expect(deal, *STATES)
    offer = offer_of(deal)
    if not offer or offer["id"] != offer_id:
        raise Conflict("this offer is no longer on the table; reload the deal")
    if offer["by_role"] == role:
        raise Forbidden("the other side has to accept your offer")
    if offer["open_minor"] != divide.open_minor(db, deal):
        _set(deal, None)
        raise Conflict("a step was settled after this offer was made; make a new offer")
    b = int(offer["buyer_bps"])
    if deal.dispute_id:
        d = db.get(EscrowDispute, deal.dispute_id)
        if d is not None and d.status == "open":
            d.status, d.resolution = "settled", {"buyer_bps": b, "seller_bps": money.BPS - b, "by": "parties"}
        if not already_done(db, deal.id, f"resolution:{deal.dispute_id}"):  # a later ruling finds it decided
            record(db, deal, user_id, "resolution_applied", None, idem_key=f"resolution:{deal.dispute_id}",
                   dispute_id=deal.dispute_id, buyer_bps=b, seller_bps=money.BPS - b, by="parties")
    divide.divide(db, deal, b, money.BPS - b, f"mutual:{offer_id}", "mutual", user_id, {"offer_id": offer_id})
    _set(deal, None)
    deal.outcome = "refunded" if b == money.BPS else "split"
    record(db, deal, user_id, "settlement_agreed", None, idem_key=f"settlement:{offer_id}", buyer_bps=b,
           seller_bps=money.BPS - b)
    tell(db, deal, ("buyer", "seller"), "escrow_agreed", "Both sides agreed how to divide the money", but=user_id)
    _maybe_finish(db, deal, user_id)
    return deal
