"""Money that goes back after a top-up was paid: refunds and chargebacks (disputes).

The custodian moves the money first and tells Agora afterwards, so these postings mirror a fact and may take a wallet
below zero when the money was already spent. A wallet below zero cannot pay anything until it is topped up.

- Refund events carry the CUMULATIVE refunded amount; only the increase is debited (`Checkout.refunded_minor`).
- A chargeback is debited when the network takes the money (`dispute_debit`) and credited back if the dispute is won
  (`dispute_credit`), once each per dispute id (`Checkout.disputed_minor` is what is out right now).
- Refunds and chargebacks together never take back more than the top-up: anything above it is held for staff.
- A share of a split plan that this exact checkout settled is open again once all of its money went back.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.notify import notify

from . import ledger, refundfail
from .currencies import format_minor
from .models import Checkout, Wallet, WebhookInbox

CHARGEBACK = "chargeback"
DISPUTE_KINDS = ("dispute_open", "dispute_debit", "dispute_credit", "dispute_closed")


def kept_minor(c: Checkout) -> int:
    """What is left of the top-up after refunds and chargebacks."""
    return c.amount_minor - int(c.refunded_minor or 0) - int(c.disputed_minor or 0)


def _wrong_currency(c: Checkout, ev: WebhookInbox) -> bool:
    return bool(ev.currency) and ev.currency.upper() != c.currency.upper()


def apply_refund(db: Session, c: Checkout, ev: WebhookInbox) -> str | None:
    if c.status in ("pending", "expired"):
        ev.last_error = "refund_before_payment"
        return None  # out of order: wait for the payment event (dead-lettered for staff if it never comes)
    if c.status == "paid":
        if _wrong_currency(c, ev):
            return "currency_mismatch"  # held for staff review: never debit in another currency
        # Stripe's charge.refunded carries amount_refunded: the CUMULATIVE refunded amount. Debit only what is
        # new since the last applied refund; duplicates and out-of-order smaller totals debit nothing.
        cumulative = int(ev.amount_minor) if ev.amount_minor is not None else c.amount_minor
        if cumulative < 0 or cumulative + int(c.disputed_minor or 0) > c.amount_minor:
            return "amount_mismatch"  # more taken back than the top-up: held for staff review
        delta = cumulative - int(c.refunded_minor or 0)
        if delta > 0:
            again = refundfail.attempt(db, c.id)
            if again and ev.raw_type not in ("order_refund", "reconcile") and _is_order(db, c):
                return "refund_state_unknown"  # may be the old message about the refund that failed: staff look
            op = f"refund:{c.id}:{cumulative}{again}"
            ledger.refund_debit(db, c.wallet_id, delta, "refund of top-up", op, source=c.provider, operation=op)
            c.refunded_minor = cumulative
        if int(c.refunded_minor or 0) >= c.amount_minor:
            c.status = "refunded"
        db.flush()
        if delta > 0:
            _after_debit(db, c, delta, "payments.topup_refunded", "A top-up was refunded",
                         "went back to the card or wallet it came from.")
    return c.status


def _is_order(db: Session, c: Checkout) -> bool:
    w = db.get(Wallet, c.wallet_id)
    return w is not None and w.owner_kind == "pool" and w.owner_id.startswith("order:")  # a one-off payment (orders.py)


def apply_dispute(db: Session, c: Checkout, ev: WebhookInbox) -> str | None:
    result = _apply_dispute(db, c, ev)
    if result in ("dispute_open", "dispute_debited", "dispute_returned", "dispute_won", "dispute_lost") and _is_order(db, c):
        from .orders import tell_dispute

        tell_dispute(db, c)
    return result


def _apply_dispute(db: Session, c: Checkout, ev: WebhookInbox) -> str | None:
    dispute_id, _, state = (ev.detail or "").partition(":")
    if not dispute_id:
        return "refund_state_unknown"
    if c.status in ("pending", "expired"):
        ev.last_error = "dispute_before_payment"
        return None
    if _wrong_currency(c, ev):
        return "currency_mismatch"
    if ev.kind == "dispute_open":
        c.dispute_state = c.dispute_state or "open"
        db.flush()
        return "dispute_open"
    if ev.kind == "dispute_closed":
        c.dispute_state = "won" if state in ("won", "warning_closed") else "lost"
        db.flush()
        return f"dispute_{c.dispute_state}"
    out_op, back_op = f"dispute:{c.id}:{dispute_id}:out", f"dispute:{c.id}:{dispute_id}:back"
    taken = ledger.posted(db, CHARGEBACK, out_op)
    if ev.kind == "dispute_debit":
        if taken is not None:
            return "dispute_debited"
        amount = int(ev.amount_minor) if ev.amount_minor is not None else kept_minor(c)
        if amount <= 0 or amount > kept_minor(c):
            return "amount_mismatch"
        ledger.refund_debit(db, c.wallet_id, amount, "chargeback of top-up", out_op, source=c.provider,
                            operation=out_op, kind=CHARGEBACK)
        c.disputed_minor = int(c.disputed_minor or 0) + amount
        c.dispute_state = c.dispute_state or "open"
        db.flush()
        _after_debit(db, c, amount, "payments.topup_disputed", "A top-up was taken back by the card network",
                     "was taken back while the card holder's bank looks at a dispute.")
        return "dispute_debited"
    if taken is None:
        ev.last_error = "reinstated_before_withdrawn"
        return None
    if ledger.posted(db, "credit", back_op) is None:
        ledger.credit(db, c.wallet_id, int(taken.amount_minor), "chargeback returned", back_op, source=c.provider,
                      operation=back_op)
        c.disputed_minor = max(0, int(c.disputed_minor or 0) - int(taken.amount_minor))
        db.flush()
        from .service import check_wallet
        from .splits import settle_from_checkout

        settle_from_checkout(db, c)
        check_wallet(db, c.wallet_id)
    return "dispute_returned"


def _after_debit(db: Session, c: Checkout, amount: int, kind: str, title: str, what: str) -> None:
    from .service import check_wallet
    from .splits import reopen_from_checkout

    if kept_minor(c) <= 0:
        reopen_from_checkout(db, c)
    if _is_order(db, c):
        title = title.replace("A top-up", "A payment")
    notify(db, c.payer_user_id, kind, title, f"{format_minor(amount, c.currency)} {what}",
           {"checkout_id": c.id, "wallet_id": c.wallet_id})
    check_wallet(db, c.wallet_id)
