"""Card payments that must not fund a deal: a payment page nobody should use any more, and money that arrived on one.

A deal has at most one live hold (`deal.hold_ref`). Cancelling, changing the terms or a staff rejection retires it: it
moves to `meta.rejected_holds`, the next funding attempt gets a new server key, and the partner is asked to close the
old payment. The buyer may still have paid a moment earlier: that money is sent back in full (`late_funding`), so a
payment can never sit on a deal that will not use it."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import sideeffects

from .base import already_done, record, tell
from .models import EscrowDeal
from .providers import get_card_provider

log = logging.getLogger("agora.escrow")
REFUND_KIND = "escrow.funding_refund"
ASK_KIND = "escrow.hold_ask"
ASK_EVERY = timedelta(hours=1)
FEE_KIND = "escrow.fee_return"
CANCEL_KIND = "escrow.hold_cancel"


def retired(deal: EscrowDeal) -> list[str]:
    return [h for h in ((deal.meta or {}).get("rejected_holds") or []) if h]


def retire_hold(db: Session, deal: EscrowDeal, actor: str | None = None, close: bool = True) -> str | None:
    """Take the live hold off the deal; returns it. `close`: also ask the partner to close the unpaid payment."""
    hold = deal.hold_ref
    if not hold or deal.rail != "card":
        return None
    meta = dict(deal.meta or {})
    meta["rejected_holds"] = [*retired(deal), hold]
    meta["fund_attempt"] = int(meta.get("fund_attempt", 1)) + 1
    deal.meta, deal.hold_ref = meta, None
    if close:
        sideeffects.enqueue(db, CANCEL_KIND, {"deal_id": deal.id, "hold_ref": hold, "account": deal.seller_account},
                            key=f"escrow:hold_cancel:{hold}")
    return hold


def enqueue_fee_return(db: Session, deal: EscrowDeal, hold: str, amount: int, key: str) -> None:
    """Agora's own part of a payment that did not stand goes back too (fees.py, application mode)."""
    sideeffects.enqueue(db, FEE_KIND, {"hold_ref": hold, "amount_minor": int(amount), "account": deal.seller_account,
                                       "key": key}, key=f"escrow:{key}")


def _split_off(deal: EscrowDeal, hold: str) -> int:
    return int(((deal.meta or {}).get("hold_fees") or {}).get(hold) or 0)


def _refund_key(hold: str) -> str:
    return f"funding_reject:{hold}"


def refund_job_key(key: str) -> str:
    """The outbox key of the refund with this partner key."""
    return f"escrow:funding_refund:{key.removeprefix('funding_reject:')}"[:200]


def enqueue_refund(db: Session, deal: EscrowDeal, hold: str, amount: int, account: str | None, key: str = "",
                   first_key: str = "") -> None:
    """`key`: only what came in on top goes back (the fee stays right), or a refund that is sent again (`first_key`: its
    first order, whose part of the fee was already asked back and must not go back twice)."""
    from . import returns

    fee = _split_off(deal, hold) if not key or first_key == _refund_key(hold) else 0
    returns.ordered(db, deal, key or _refund_key(hold), hold, amount, account or deal.seller_account)
    sideeffects.enqueue(db, REFUND_KIND, {"deal_id": deal.id, "hold_ref": hold, "amount_minor": int(amount),
                                          "account": account or deal.seller_account, "fee_minor": fee,
                                          **({"key": key} if key else {}),
                                          **({"fee_key": f"{first_key}:fee"} if first_key else {})},
                        key=refund_job_key(key or _refund_key(hold)))


def late_funding(db: Session, deal: EscrowDeal, evt: dict[str, Any]) -> dict[str, Any]:
    """The partner says a RETIRED payment was paid after all: all of it goes back, once."""
    hold, amount = str(evt["hold_ref"]), evt.get("amount_minor")
    key = f"late_funding:{hold}"[:128]
    out = {"deal_id": deal.id, "state": deal.state, "refunded": True}
    if already_done(db, deal.id, key):
        return out
    record(db, deal, None, "late_funding_refunded", None, idem_key=key, amount_minor=amount,
           currency=evt.get("currency"), hold_ref=hold)
    if amount is None:
        log.error("late funding without an amount: deal=%s; refund it at the partner by hand", deal.id)
        return {**out, "refunded": False}
    enqueue_refund(db, deal, hold, int(amount), evt.get("account"))
    tell(db, deal, ("buyer",), "escrow_refund", "Your payment was sent back: the deal was not open for it any more")
    return out


def apply_if_paid(db: Session, deal: EscrowDeal) -> bool:
    """Ask the partner whether the live payment was made after all (its message can be late or lost). `deal` is locked."""
    from .webhooks import apply_funded

    ask = getattr(get_card_provider(), "hold_event", None)
    evt = ask(deal.hold_ref, deal.seller_account) if ask is not None and deal.hold_ref else None
    if evt is None:
        return False
    apply_funded(db, deal, evt)
    return True


def reconcile(db: Session, now: datetime) -> list[dict[str, Any]]:
    """Job: accepted deals whose payment page was opened and nothing was heard since. Asked once an hour, after commit."""
    out = []
    for deal in db.scalars(select(EscrowDeal).where(EscrowDeal.state == "accepted", EscrowDeal.hold_ref.is_not(None),
                                                    EscrowDeal.rail == "card").order_by(EscrowDeal.updated_at).limit(200)):
        seen = (deal.meta or {}).get("hold_asked_at")
        if seen and now - datetime.fromisoformat(seen) < ASK_EVERY:
            continue
        deal.meta = {**(deal.meta or {}), "hold_asked_at": now.isoformat()}
        if sideeffects.enqueue(db, ASK_KIND, {"deal_id": deal.id, "hold_ref": deal.hold_ref},
                               key=f"escrow:hold_ask:{deal.id}"):
            out.append({"deal_id": deal.id, "milestone_id": None, "action": "payment_asked"})
    return out


@sideeffects.handler(ASK_KIND)
def ask_partner(db: Session, payload: dict[str, Any]) -> None:
    """A live payment that was made funds the deal; a retired one goes back to the buyer (webhooks.apply_funded)."""
    from .payout import lock_deal
    from .webhooks import apply_funded

    deal = db.get(EscrowDeal, payload["deal_id"])
    ask = getattr(get_card_provider(), "hold_event", None)
    evt = ask(payload["hold_ref"], payload.get("account") or deal.seller_account) if deal is not None and ask else None
    if evt is not None:
        apply_funded(db, lock_deal(db, payload["deal_id"]), evt)


@sideeffects.handler(CANCEL_KIND)
def cancel_at_partner(db: Session, payload: dict[str, Any]) -> None:
    """Best effort: a payment already made cannot be closed; its `funded` event then triggers the refund."""
    close = getattr(get_card_provider(), "cancel_hold", None)
    if close is None:
        return
    try:
        close(payload["hold_ref"], payload.get("account"))
    except Exception:  # noqa: BLE001
        log.info("the partner did not close payment %s (already paid or closed)", payload["hold_ref"])
        if payload.get("deal_id"):  # paid a moment earlier: do not depend on the partner's message to send it back
            ask_partner(db, payload)


@sideeffects.handler(REFUND_KIND, isolated=True)
def refund_rejected_funding(db: Session, payload: dict[str, Any]) -> None:
    """Isolated (own transaction). The partner is asked for a refund with this key first, so a retry after a
    crash past the partner's idempotency window never refunds twice; a partner without lookup -> plain POST
    with the same idempotency key (the only option it offers)."""
    from . import returns

    deal = db.get(EscrowDeal, payload["deal_id"])
    if deal is None:
        return
    prov, key = get_card_provider(), str(payload.get("key") or _refund_key(payload["hold_ref"]))
    account = payload.get("account") or deal.seller_account  # rows queued before the fix carry no account
    find = getattr(prov, "find_by_key", None)
    found = find("refund", key, hold_ref=payload["hold_ref"], seller_account=account) if find is not None else None
    if found is not None:
        returns.answered(db, key, found)
        return
    if payload.get("fee_minor"):  # first: the refund is paid from the seller's balance
        _return_fee({**payload, "amount_minor": payload["fee_minor"], "key": payload.get("fee_key") or f"{key}:fee",
                     "account": account})
    res = prov.refund(payload["hold_ref"], int(payload["amount_minor"]), key, seller_account=account)
    returns.answered(db, key, res if isinstance(res, dict) else {})


def _return_fee(payload: dict[str, Any]) -> None:
    prov, key = get_card_provider(), str(payload["key"])
    if prov.find_by_key("fee_refund", key, hold_ref=payload["hold_ref"], seller_account=payload.get("account")) is None:
        prov.refund_fee(payload["hold_ref"], int(payload["amount_minor"]), key, seller_account=payload.get("account"))


@sideeffects.handler(FEE_KIND, isolated=True)
def return_fee(db: Session, payload: dict[str, Any]) -> None:
    _return_fee(payload)
