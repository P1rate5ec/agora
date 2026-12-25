"""The buyer's bank contests a card payment (a chargeback). The bank, not Agora, decides; Agora must not pay out or
refund the same money a second time meanwhile.

- opened: payouts, refunds and time-outs of the deal wait; both sides are told (the seller has the evidence pack).
- won: everything goes on as before.
- lost: the bank already gave the money back. When it covers every open step, those steps are settled as refunded by
  the bank, without any partner call. A partial loss goes to staff as a dispute, because nobody can guess the rest.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import Conflict

from .base import already_done, milestones, record, tell
from .finish import SETTLED, _maybe_finish
from .models import EscrowDeal


def contested(deal: EscrowDeal) -> bool:
    return ((deal.meta or {}).get("chargeback") or {}).get("status") == "open"


def require_uncontested(deal: EscrowDeal) -> None:
    if contested(deal):
        raise Conflict("the buyer's bank is reviewing this card payment; the deal's money waits for its answer")


def on_event(db: Session, deal: EscrowDeal, evt: dict[str, Any]) -> dict[str, Any]:
    """`deal` is locked. `evt`: chargeback_opened | chargeback_closed with status won/lost and amount_minor."""
    kind, status = evt["type"], str(evt.get("status") or "")
    key = f"{kind}:{evt.get('object_id') or evt.get('event_id') or deal.hold_ref}"[:128]
    out = {"deal_id": deal.id, "state": deal.state}
    seen = (deal.meta or {}).get("chargeback") or {}
    if already_done(db, deal.id, key) or (kind == "chargeback_opened" and seen.get("status") in ("won", "lost")
                                          and seen.get("id") == evt.get("object_id")):
        return {**out, "duplicate": True}
    amount = int(evt.get("amount_minor") or 0)
    if kind == "chargeback_opened":
        _set(deal, evt, "open", amount)
        record(db, deal, None, kind, None, idem_key=key, amount_minor=amount)
        tell(db, deal, ("buyer", "seller"), "escrow_chargeback", "A card payment is being contested at the bank")
        return out
    if status != "lost":  # won, or withdrawn by the cardholder ("warning_closed")
        _set(deal, evt, "won", amount)
        record(db, deal, None, kind, None, idem_key=key, result="won")
        tell(db, deal, ("buyer", "seller"), "escrow_chargeback", "The bank kept the card payment; the deal goes on")
        return out
    _set(deal, evt, "lost", amount)
    record(db, deal, None, kind, None, idem_key=key, result="lost", amount_minor=amount)
    tell(db, deal, ("buyer", "seller"), "escrow_chargeback", "The bank gave a card payment back to the buyer")
    if deal.state not in ("funded", "in_progress", "disputed"):
        return out
    waiting = [m for m in milestones(db, deal.id) if m.state in ("pending", "delivered")]
    if waiting and amount >= sum(m.amount_minor for m in milestones(db, deal.id) if m.state not in SETTLED):
        for m in waiting:
            m.payout = {"gross": m.amount_minor, "buyer_refund": m.amount_minor, "seller_net": 0, "fee": 0,
                        "outcome": "chargeback", "status": "paid"}
            m.state = "refunded"
            record(db, deal, None, "milestone_refunded", None, milestone_id=m.id, reason="chargeback")
        _maybe_finish(db, deal, None)
    elif waiting and deal.state != "disputed":
        from .disputes import open_for_staff

        open_for_staff(db, deal, "The buyer's bank took back only part of this payment.")
    return {**out, "state": deal.state}


def _set(deal: EscrowDeal, evt: dict[str, Any], status: str, amount: int) -> None:
    deal.meta = {**(deal.meta or {}), "chargeback": {"status": status, "amount_minor": amount,
                                                     "id": evt.get("object_id")}}
