"""Payments that go back to the buyer before or beside the deal (it was cancelled, did not match, or was too much), one
row each (`escrow_returns`), from the order to the partner until the bank has them. holds.py orders and sends them.

A refund the partner had accepted can still fail days later (a closed card), and an order can die on the way. Neither is
lost: the row becomes `failed`, the buyer is told, and it waits in the staff queue until staff send it again (a new order
with its own key) or record that they returned the money by hand."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.errors import Conflict, NotFound
from agora.core.models import User
from agora.core.notify import notify

from .base import _aware, record, tell
from .models import EscrowDeal, EscrowReturn
from .payout import POLL_AFTER, _locking, lock_deal, normalize
from .providers import get_card_provider

log = logging.getLogger("agora.escrow")
ASK_KIND = "escrow.return_ask"
LOST_AFTER = timedelta(hours=6)  # an order nobody works on any more
SENT = ("sent", "paid")


def ordered(db: Session, deal: EscrowDeal, key: str, hold: str, amount: int, account: str | None) -> None:
    """The refund was put in the outbox."""
    if db.scalar(select(EscrowReturn.id).where(EscrowReturn.key == key)) is None:
        db.add(EscrowReturn(deal_id=deal.id, key=key, hold_ref=hold, amount_minor=int(amount), currency=deal.currency,
                            account=account or ""))
        db.flush()


def _row(db: Session, **by: str) -> EscrowReturn | None:
    q = select(EscrowReturn)
    for name, value in by.items():
        q = q.where(getattr(EscrowReturn, name) == value)
    return db.execute(_locking(db, q)).scalars().first()


def answered(db: Session, key: str, res: dict[str, Any]) -> None:
    """The partner took the order (or refused it at once)."""
    deal_id = db.scalar(select(EscrowReturn.deal_id).where(EscrowReturn.key == key))
    if deal_id is None:
        return  # ordered before these rows were kept
    lock_deal(db, deal_id)
    row = _row(db, key=key)
    if row is None:
        return
    row.provider_ref = str(res.get("ref") or "") or row.provider_ref
    _apply(db, row, normalize("refund", res.get("status")))


def on_event(db: Session, evt: dict[str, Any]) -> dict[str, Any] | None:
    """A partner message about a refund that is not a step of the deal; None when it is not one of ours either."""
    ref = str(evt.get("object_id") or "")
    found = db.scalar(select(EscrowReturn).where(EscrowReturn.provider_ref == ref)) if ref else None
    if found is None:
        return None
    lock_deal(db, found.deal_id)  # one order for every writer: the deal, then the row
    row = _row(db, id=found.id)
    if row is None:
        return None
    _apply(db, row, "paid" if evt.get("type") == "refunded" else normalize("refund", evt.get("status")))
    return {"deal_id": row.deal_id, "refund_id": row.id, "status": row.status}


def _apply(db: Session, row: EscrowReturn, status: str) -> None:
    if row.status not in ("ordered", *SENT):
        return  # failed and settled are final for a row: staff send a new one
    if status == "failed":
        _failed(db, row)
    elif status == "paid" or row.status == "ordered":
        row.status = "paid" if status == "paid" else "sent"
    db.flush()


def _failed(db: Session, row: EscrowReturn) -> None:
    row.status = "failed"
    db.flush()
    deal = db.get(EscrowDeal, row.deal_id)
    if deal is None:
        return
    record(db, deal, None, "refund_failed", None, idem_key=f"refund_failed:{row.id}", amount_minor=row.amount_minor,
           currency=row.currency)
    tell(db, deal, ("buyer",), "escrow_refund_failed",
         "Your payment could not be sent back to your card yet: Agora staff are looking at it")
    log.error("escrow: a payment could not be sent back, staff decide (deal=%s refund=%s)", deal.id, row.id)
    for uid in db.scalars(select(User.id).where(User.is_admin.is_(True), User.is_agent.is_(False), User.status == "active")):
        notify(db, uid, "escrow_staff_refund_failed", "A buyer's payment could not be sent back",
               "Open the deals page for staff to send it again or settle it by hand.", {"link": "/escrow-staff"})


def follow(db: Session, now: datetime) -> list[dict[str, Any]]:
    """Job: ask about refunds the partner has not confirmed, and give orders that died on the way to staff."""
    from .holds import refund_job_key

    out = []
    for row in db.scalars(select(EscrowReturn).where(EscrowReturn.status.in_(("ordered", "sent")))
                          .order_by(EscrowReturn.updated_at).limit(200)).all():
        since = now - _aware(row.checked_at or row.updated_at)
        if row.status == "sent" and since >= POLL_AFTER:
            row.checked_at = now
            if sideeffects.enqueue(db, ASK_KIND, {"return_id": row.id}, key=f"escrow:return_ask:{row.id}"):
                out.append({"deal_id": row.deal_id, "milestone_id": None, "action": "refund_asked"})
        elif row.status == "ordered" and since >= LOST_AFTER and db.scalar(select(sideeffects.SideEffect.id).where(
                sideeffects.SideEffect.key == refund_job_key(row.key), sideeffects.SideEffect.status == "pending")) is None:
            lock_deal(db, row.deal_id)
            fresh = _row(db, id=row.id)
            if fresh is not None and fresh.status == "ordered":
                _failed(db, fresh)
                out.append({"deal_id": row.deal_id, "milestone_id": None, "action": "refund_failed"})
    return out


@sideeffects.handler(ASK_KIND)
def _ask(db: Session, payload: dict[str, Any]) -> None:
    row = db.get(EscrowReturn, payload["return_id"])
    fetch = getattr(get_card_provider(), "refund_status", None)
    if row is None or row.status != "sent" or not row.provider_ref or fetch is None:
        return
    res = fetch(row.provider_ref, row.account or None)
    on_event(db, {"object_id": row.provider_ref, "type": "refund_updated", "status": res.get("status")})


# --- staff -----------------------------------------------------------------------------------------
def failed(db: Session, limit: int = 100) -> list[tuple[EscrowReturn, EscrowDeal]]:
    rows = db.execute(select(EscrowReturn, EscrowDeal).join(EscrowDeal, EscrowDeal.id == EscrowReturn.deal_id)
                      .where(EscrowReturn.status == "failed").order_by(EscrowReturn.updated_at).limit(limit)).all()
    return [(r, d) for r, d in rows]


def deal_of(db: Session, return_id: str) -> EscrowDeal:
    row = db.get(EscrowReturn, return_id)
    deal = db.get(EscrowDeal, row.deal_id) if row is not None else None
    if deal is None:
        raise NotFound("refund not found")
    return deal


def decide(db: Session, return_id: str, staff_id: str, again: bool, note: str = "") -> dict[str, Any]:
    """Send a failed refund again, or record that the buyer got the money another way."""
    from . import holds

    deal = lock_deal(db, deal_of(db, return_id).id)
    row = _row(db, id=return_id)
    if row is None or row.status != "failed":
        raise Conflict("this refund is not waiting for a decision any more")
    row.status, row.note = "again" if again else "settled", note[:500]
    db.flush()
    if again:
        base, n = row.key.split(":again", 1)[0], row.attempt + 1
        key = f"{base}:again{n}"
        holds.enqueue_refund(db, deal, row.hold_ref, row.amount_minor, row.account or None, key=key, first_key=base)
        new = _row(db, key=key)
        if new is not None:
            new.attempt = n
        tell(db, deal, ("buyer",), "escrow_refund", "Your payment is being sent back to your card again")
    else:
        tell(db, deal, ("buyer",), "escrow_refund", "Agora staff recorded that your payment was returned to you another way")
    record(db, deal, staff_id, "refund_again" if again else "refund_by_hand", None,
           idem_key=f"refund_decided:{row.id}", amount_minor=row.amount_minor, note=note[:500])
    return {"refund_id": row.id, "deal_id": deal.id, "status": row.status}
