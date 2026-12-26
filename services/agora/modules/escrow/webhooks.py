"""Card partner webhooks (signature already checked by the provider's `parse_webhook`).

- Funding (Kimi H11): a `funded` event marks the deal funded only when the partner object matches the deal exactly:
  amount received == deal total, same currency, the deal's own payment intent, connected account and deal metadata.
  Anything else (including a missing amount) puts the deal in `funding_held` for staff review; it is NOT funded.
- Payouts/refunds (Kimi C4): `released`/`release_failed`/`payout_updated`/`refund_updated` events update the
  matching `EscrowPayout` row via `payout.apply_update` (duplicates and stale events are no-ops).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound

from . import chargebacks, holds, payout, returns
from .holds import REFUND_KIND, refund_rejected_funding  # noqa: F401 - re-exported
from .models import EscrowDeal, EscrowPayout
from .providers import get_card_provider

PAYOUT_EVENTS = {"released": "paid", "release_failed": "failed", "payout_updated": None, "refund_updated": None,
                 "refunded": None}
DEAL_EVENTS = ("funded", "kyc_cleared", "funding_failed", "refunded", "chargeback_opened", "chargeback_closed")


def funding_problems(deal: EscrowDeal, evt: dict[str, Any]) -> list[str]:
    out = []
    amount = evt.get("amount_minor")
    if amount is None:
        out.append("the partner event carries no received amount")
    elif int(amount) != int(deal.total_minor):
        out.append(f"received {amount} but the deal total is {deal.total_minor}")
    cur = str(evt.get("currency") or "")
    if not cur:
        out.append("the partner event carries no currency")
    elif cur.upper() != deal.currency.upper():
        out.append(f"currency {cur.upper()} differs from the deal's {deal.currency}")
    if evt.get("deal_id") != deal.id:
        out.append("the payment is not tagged with this deal")
    if deal.seller_account and evt.get("account") != deal.seller_account:
        out.append("the payment landed on another connected account")
    return out


def apply_funded(db: Session, deal: EscrowDeal, evt: dict[str, Any]) -> dict:
    """`deal` is locked. The partner says a payment was made: by its message, or because it was asked."""
    from .service import mark_funded, record

    evt = _by_payment(deal, evt)
    if evt.get("hold_ref") in holds.retired(deal):  # cancelled, changed or rejected meanwhile: it goes back
        return holds.late_funding(db, deal, evt)
    if deal.state != "accepted":
        return {"deal_id": deal.id, "state": deal.state}  # duplicate / late event: nothing to do
    problems = funding_problems(deal, evt)
    if problems:
        record(db, deal, None, "funding_held", "funding_held", idem_key=f"funding_held:{deal.hold_ref}",
               problems=problems, amount_minor=evt.get("amount_minor"), currency=evt.get("currency"),
               event_id=evt.get("event_id"), account=evt.get("account"))
        return {"deal_id": deal.id, "state": deal.state, "held": problems}
    meta = dict(deal.meta or {})
    meta["funding"] = {"amount_minor": int(evt["amount_minor"]), "currency": str(evt["currency"]).upper(),
                       "event_id": evt.get("event_id")}
    deal.meta = meta
    mark_funded(db, deal, "card", int(evt["amount_minor"]))
    return {"deal_id": deal.id, "state": deal.state}


def _by_payment(deal: EscrowDeal, evt: dict[str, Any]) -> dict[str, Any]:
    """A hosted payment page has its own id; the payment made on it has another, which refunds and disputes name. From
    the first message on, the deal goes by the payment, and `meta.pages` still recognises the page."""
    page, paid = evt.get("hold_ref"), evt.get("payment_ref")
    pages = dict((deal.meta or {}).get("pages") or {})
    if paid and page and page != paid:
        pages[page] = paid
        meta = {**(deal.meta or {}), "pages": pages}
        fees_split = dict(meta.get("hold_fees") or {})
        if page in fees_split:
            meta["hold_fees"] = {**fees_split, paid: fees_split[page]}
        if page in holds.retired(deal):
            meta["rejected_holds"] = [paid if h == page else h for h in holds.retired(deal)]
        deal.meta = meta
        if deal.hold_ref == page:
            deal.hold_ref = paid
    return {**evt, "hold_ref": pages.get(str(page), page)}


def _payout_event(db: Session, evt: dict[str, Any]) -> dict:
    ref = evt.get("object_id")
    row = db.execute(select(EscrowPayout).where(EscrowPayout.provider_ref == ref)).scalars().first() if ref else None
    if row is None and evt["type"] in ("refund_updated", "refunded"):  # not a step: a payment that went back whole
        done = returns.on_event(db, evt)
        if done is not None:
            return done
    if row is None:  # e.g. the partner answered before our outbox committed the ref: let the partner retry
        raise NotFound("unknown payout")
    status = PAYOUT_EVENTS.get(evt["type"]) or payout.normalize(row.op, evt.get("status"))
    return payout.apply_update(db, row.id, status, event_id=evt.get("event_id"), amount_minor=evt.get("amount_minor"),
                               currency=evt.get("currency"), provider_status=evt.get("status"))


def _deal_of(db: Session, evt: dict[str, Any]) -> EscrowDeal | None:
    """By its live payment; a retired payment is recognised by the deal tag the partner object carries."""
    ref = evt.get("hold_ref")
    if not ref:
        return None
    deal = db.execute(select(EscrowDeal).where(EscrowDeal.hold_ref == ref)).scalar_one_or_none()
    if deal is None and evt.get("deal_id"):
        tagged = db.get(EscrowDeal, str(evt["deal_id"]))
        deal = tagged if tagged is not None and (
            ref in holds.retired(tagged) or ref in ((tagged.meta or {}).get("pages") or {})) else None
    return deal


def card_webhook(db: Session, body: bytes, signature: str) -> dict:
    evt = get_card_provider().parse_webhook(body, signature)
    if evt.get("type") == "account_ready" and evt.get("account"):  # partner finished the seller's KYC
        deals = db.execute(select(EscrowDeal).where(EscrowDeal.seller_account == evt["account"])).scalars().all()
        for d in deals:
            d.kyc_cleared = True
        return {"account": evt["account"], "deals": len(deals)}
    if evt.get("type") in PAYOUT_EVENTS and evt.get("object_id"):
        return _payout_event(db, evt)
    if evt.get("type") not in DEAL_EVENTS:
        return {"ignored": str(evt.get("type") or "")[:64]}  # answered 200, or the partner repeats it for days
    deal = _deal_of(db, evt)
    if deal is None:
        raise NotFound("unknown hold")
    deal = payout.lock_deal(db, deal.id)
    if evt["type"] == "funded":
        return apply_funded(db, deal, evt)
    if evt["type"] == "kyc_cleared":
        deal.kyc_cleared = True
    if evt["type"] == "funding_failed" and deal.state == "accepted" and evt.get("hold_ref") == deal.hold_ref:
        _funding_failed(db, deal, evt)
    if evt["type"] in ("chargeback_opened", "chargeback_closed"):
        return chargebacks.on_event(db, deal, evt)
    return {"deal_id": deal.id, "state": deal.state}


def _funding_failed(db: Session, deal: EscrowDeal, evt: dict[str, Any]) -> None:
    from .service import already_done, record, tell

    key = f"funding_failed:{evt.get('event_id') or deal.hold_ref}"[:128]
    if not already_done(db, deal.id, key):
        record(db, deal, None, "funding_failed", None, idem_key=key)
        tell(db, deal, ("buyer",), "escrow_funding_failed", "Your card payment did not go through; you can try again")


def _accept_problem(deal: EscrowDeal, held: dict[str, Any]) -> str | None:
    """Why a held payment can never carry this deal: paying out from it would fail later, with the work done."""
    amount, cur, account = held.get("amount_minor"), str(held.get("currency") or ""), held.get("account")
    if amount is not None and int(amount) < deal.total_minor:
        return "less money arrived than the deal costs"
    if cur and cur.upper() != deal.currency.upper():
        return "the money arrived in another currency"
    if account and deal.seller_account and account != deal.seller_account:
        return "the money arrived on another account than the seller's"
    return None


def review_funding(db: Session, deal_id: str, moderator_id: str, accept: bool, note: str = "") -> dict:
    """Staff decide a held funding after checking it with the partner. Accept -> funded (what came in on top of the
    deal total goes back to the buyer). Reject -> the received amount is refunded to the buyer (after commit) and the
    buyer can fund again (new server key)."""
    from .service import funding_status, get_deal, mark_funded, record, tell

    deal = payout.lock_deal(db, get_deal(db, deal_id).id)
    if deal.state != "funding_held":
        raise Conflict(f"deal is {deal.state}; expected funding_held")
    held = next((e.data for e in _events(db, deal.id, "funding_held")), {})
    amount = held.get("amount_minor")
    if accept:
        problem = _accept_problem(deal, held)
        if problem:
            raise Conflict(f"this payment cannot carry the deal: {problem}. Send it back; the buyer can pay again")
        extra = max(0, int(amount) - deal.total_minor) if amount is not None else 0
        if extra and deal.hold_ref:
            holds.enqueue_refund(db, deal, deal.hold_ref, extra, held.get("account"), key=f"overpaid:{deal.hold_ref}")
        record(db, deal, moderator_id, "funding_reviewed", None, accepted=True, note=note[:500], refund_minor=extra)
        mark_funded(db, deal, "card_reviewed", reviewed=True)
        return funding_status(deal)
    # refund on the account the money actually landed on (it may differ from the deal's: that is why it was held)
    if amount and deal.hold_ref:
        holds.enqueue_refund(db, deal, deal.hold_ref, int(amount), held.get("account"))
    hold = holds.retire_hold(db, deal, moderator_id, close=False)
    # the key marks this payment as sent back, so a repeated partner event does not refund or announce it again
    record(db, deal, moderator_id, "funding_reviewed", "accepted", idem_key=f"late_funding:{hold}"[:128],
           accepted=False, note=note[:500], hold_ref=hold, refund_minor=amount)
    tell(db, deal, ("buyer",), "escrow_refund", "Your payment did not match the deal and was sent back; you can pay again")
    return funding_status(deal)


def _events(db: Session, deal_id: str, action: str) -> list:
    from .models import EscrowEvent

    return list(db.execute(select(EscrowEvent).where(EscrowEvent.deal_id == deal_id, EscrowEvent.action == action)
                           .order_by(EscrowEvent.created_at.desc())).scalars())
