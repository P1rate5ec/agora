"""Card payments that must not fund a deal: a payment page nobody should use any more, and money that arrived on one.

A deal has at most one live hold (`deal.hold_ref`). Cancelling, changing the terms or a staff rejection retires it: it
moves to `meta.rejected_holds`, the next funding attempt gets a new server key, and the partner is asked to close the
old payment. The buyer may still have paid a moment earlier: that money is sent back in full (`late_funding`), so a
payment can never sit on a deal that will not use it."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from agora.core import sideeffects

from .base import already_done, record, tell
from .models import EscrowDeal
from .providers import get_card_provider

log = logging.getLogger("agora.escrow")
REFUND_KIND = "escrow.funding_refund"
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
        sideeffects.enqueue(db, CANCEL_KIND, {"hold_ref": hold, "account": deal.seller_account},
                            key=f"escrow:hold_cancel:{hold}")
    return hold


def enqueue_refund(db: Session, deal: EscrowDeal, hold: str, amount: int, account: str | None, key: str = "") -> None:
    sideeffects.enqueue(db, REFUND_KIND, {"deal_id": deal.id, "hold_ref": hold, "amount_minor": int(amount),
                                          "account": account or deal.seller_account, **({"key": key} if key else {})},
                        key=f"escrow:funding_refund:{key or hold}")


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


@sideeffects.handler(REFUND_KIND, isolated=True)
def refund_rejected_funding(db: Session, payload: dict[str, Any]) -> None:
    """Isolated (own transaction). The partner is asked for a refund with this key first, so a retry after a
    crash past the partner's idempotency window never refunds twice; a partner without lookup -> plain POST
    with the same idempotency key (the only option it offers)."""
    deal = db.get(EscrowDeal, payload["deal_id"])
    if deal is None:
        return
    prov, key = get_card_provider(), str(payload.get("key") or f"funding_reject:{payload['hold_ref']}")
    account = payload.get("account") or deal.seller_account  # rows queued before the fix carry no account
    find = getattr(prov, "find_by_key", None)
    if find is not None and find("refund", key, hold_ref=payload["hold_ref"], seller_account=account) is not None:
        return
    prov.refund(payload["hold_ref"], int(payload["amount_minor"]), key, seller_account=account)
