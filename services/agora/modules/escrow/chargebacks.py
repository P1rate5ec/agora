"""The buyer's bank contests a card payment (a chargeback). The bank, not Agora, decides; Agora must not pay out or
refund the same money a second time meanwhile.

- opened: payouts, refunds and time-outs of the deal wait; both sides are told (the seller has the evidence pack).
  A payout or refund that was planned but not sent waits too (payout.run_payout).
- won: everything goes on as before, planned movements included.
- lost: the bank already gave the money back. When it covers every open step, those steps are settled as refunded by
  the bank, without any partner call, and planned movements that were not sent are called off. A partial loss goes to
  staff as a dispute, and what was planned stops for staff, because nobody can guess the rest.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import Conflict

from . import fees
from .base import already_done, milestones, record, tell
from .finish import SETTLED, _maybe_finish
from .models import EscrowDeal, EscrowMilestone, EscrowPayout

UNSENT = ("requested", "failed", "reversed")  # nothing of these rows is at the partner now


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
        _resume_planned(db, deal)
        return out
    _set(deal, evt, "lost", amount)
    record(db, deal, None, kind, None, idem_key=key, result="lost", amount_minor=amount)
    tell(db, deal, ("buyer", "seller"), "escrow_chargeback", "The bank gave a card payment back to the buyer")
    if deal.state not in ("funded", "in_progress", "disputed", "settling"):
        return out
    open_steps = [m for m in milestones(db, deal.id) if m.state not in SETTLED]
    waiting = [m for m in open_steps if m.state in ("pending", "delivered")]
    if open_steps and amount >= sum(_unpaid(db, m) for m in open_steps):
        deal.meta = {**deal.meta, "chargeback": {**deal.meta["chargeback"], "covers": True}}
        for m in open_steps:
            _refunded_by_bank(db, deal, m)
        _maybe_finish(db, deal, None)
        return {**out, "state": deal.state}
    for m in open_steps:
        if m not in waiting:
            _stop_for_staff(db, deal, m)
    if waiting and deal.state in ("funded", "in_progress"):
        from .disputes import open_for_staff

        open_for_staff(db, deal, "The buyer's bank took back only part of this payment.")
    return {**out, "state": deal.state}


def lost(deal: EscrowDeal) -> bool:
    return ((deal.meta or {}).get("chargeback") or {}).get("status") == "lost"


def settle_failed(db: Session, deal: EscrowDeal, ms: EscrowMilestone) -> bool:
    """A movement that was at the partner when the bank gave everything back has failed: it must not be retried."""
    if not lost(deal) or not deal.meta["chargeback"].get("covers"):
        return False
    _refunded_by_bank(db, deal, ms)
    _maybe_finish(db, deal, None)
    return True


def _rows(db: Session, ms: EscrowMilestone) -> list[EscrowPayout]:
    from .payout import LIVE, rows_of

    return [r for r in rows_of(db, ms.id) if r.status in LIVE]


def _unpaid(db: Session, ms: EscrowMilestone) -> int:
    """What of a step is still in the seller's balance: all of it, less what already went out."""
    return ms.amount_minor - sum(r.amount_minor for r in _rows(db, ms)
                                 if r.status == "paid" and r.op != "fee_refund")


def _refunded_by_bank(db: Session, deal: EscrowDeal, ms: EscrowMilestone) -> None:
    """The bank gave the buyer this step's money: call off what was planned but not sent. A movement that is at the
    partner right now cannot be called off; its own answer settles the step."""
    rows = _rows(db, ms)
    for r in rows:
        if r.status in UNSENT:
            r.status = "cancelled"
    db.flush()
    if any(r.status in ("sending", "pending") for r in rows):
        return
    refunded = _unpaid(db, ms) + sum(r.amount_minor for r in rows if r.status == "paid" and r.op == "refund")
    fee = sum(r.fee_minor for r in rows if r.status == "paid" and r.op == "release")
    ms.payout = {"gross": ms.amount_minor, "buyer_refund": refunded, "seller_net": ms.amount_minor - refunded - fee,
                 "fee": fee, "outcome": "chargeback", "status": "paid"}
    ms.state = "refunded" if refunded == ms.amount_minor else "split"
    record(db, deal, None, "milestone_refunded", None, milestone_id=ms.id, reason="chargeback")
    fees.on_taken_back(db, deal, ms, fee)


def _stop_for_staff(db: Session, deal: EscrowDeal, ms: EscrowMilestone) -> None:
    """A planned movement after a partial loss: the balance may not cover it any more, so staff look first."""
    if any(r.status in UNSENT for r in _rows(db, ms)) and not (ms.payout or {}).get("escalated"):
        ms.payout = {**(ms.payout or {}), "escalated": True}
        record(db, deal, None, "payout_escalated", None, milestone_id=ms.id, reason="chargeback")


def _resume_planned(db: Session, deal: EscrowDeal) -> None:
    from .payout import enqueue, pending

    for ms in milestones(db, deal.id):
        if pending(ms):
            enqueue(db, ms.id, None)


def _set(deal: EscrowDeal, evt: dict[str, Any], status: str, amount: int) -> None:
    deal.meta = {**(deal.meta or {}), "chargeback": {"status": status, "amount_minor": amount,
                                                     "id": evt.get("object_id")}}
