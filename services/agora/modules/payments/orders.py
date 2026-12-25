"""One-off payments: pay an exact price for one thing by card, without keeping a balance.

Each thing being bought ("surveys:<survey id>") has its own transit wallet (pool `order:<purpose>`), so the money of one
order can never be spent on, or confused with, anything else:

1. `pay_once` opens (or finds again) the hosted page for the exact price. Nothing is rounded up.
2. The partner's signed message credits the transit wallet, once, and `payments.order_paid` is published. The module that
   sells the thing checks it can still deliver and charges the transit wallet, or calls `refund_order`.
3. `refund_order` sends unused payments back to the card they came from. The ledger is debited once, when the partner has
   accepted the refund.
4. `settle_orders` (worker) publishes `payments.order_paid` again for money nobody used (a missed event, a pause) and
   after UNUSED_AFTER sends it back.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events, sideeffects
from agora.core.errors import BadRequest
from agora.core.ids import utcnow

from . import inbox, ledger, refundfail
from .checkout import checkout_dict, create_checkout, limit_open_checkouts
from .currencies import CRYPTO, format_minor, min_topup
from .killswitch import payments_paused
from .models import Checkout, LedgerEntry, Wallet, WebhookInbox
from .providers import get_provider, method_mode
from .returns import kept_minor

log = logging.getLogger("agora.payments")
PREFIX = "order:"
REUSE = timedelta(minutes=30)
UNUSED_AFTER = timedelta(hours=24)
ASK_AGAIN = timedelta(hours=24)
REFUND = "payments.order_refund"
CLOSE = "payments.order_close"
OFFER = "payments.order_offer"
DISPUTE = "payments.order_dispute"

events.register_persisted_fields("payments.order_paid", ("purpose", "wallet_id", "checkout_id", "payer_user_id"))
events.register_persisted_fields("payments.order_disputed", ("purpose", "wallet_id", "checkout_id", "payer_user_id", "state"))


def card_available() -> bool:
    return method_mode("card") != "unavailable"


def is_order(w: Wallet) -> bool:
    return w.owner_kind == "pool" and w.owner_id.startswith(PREFIX)


def purpose_of(w: Wallet) -> str | None:
    return w.owner_id[len(PREFIX):] if is_order(w) else None


def _wallets(db: Session, purpose: str) -> list[Wallet]:
    return list(db.execute(select(Wallet).where(Wallet.owner_kind == "pool", Wallet.owner_id == PREFIX + purpose)
                           .order_by(Wallet.id)).scalars())


def _returning(db: Session, wallet_id: str) -> int:
    """Money on its way back to a card: asked for, not debited yet."""
    rows = db.execute(select(Checkout).where(Checkout.wallet_id == wallet_id, Checkout.status == "paid",
                                             Checkout.refund_requested_at.is_not(None))).scalars()
    return sum(kept_minor(c) for c in rows)


def available(db: Session, purpose: str, currency: str) -> dict | None:
    """Money paid for this order and not used yet: {"wallet_id", "available_minor"}. None when nothing was ever opened."""
    for w in _wallets(db, purpose):
        if w.currency == currency.upper():
            ledger.lock_wallets(db, w.id)
            return {"wallet_id": w.id, "available_minor": ledger.balance(db, w.id) - _returning(db, w.id)}
    return None


def pending(db: Session, purpose: str, payer_user_id: str) -> dict | None:
    """The payer's payment page that is still open for this order."""
    ids = [w.id for w in _wallets(db, purpose)]
    c = db.execute(select(Checkout).where(
        Checkout.wallet_id.in_(ids), Checkout.payer_user_id == payer_user_id, Checkout.status == "pending",
        Checkout.url != "").order_by(Checkout.created_at.desc()).limit(1)).scalar_one_or_none() if ids else None
    return checkout_dict(c) if c else None


def pay_once(db: Session, purpose: str, payer_user_id: str, amount_minor: int, currency: str, description: str) -> dict:
    """The hosted card page for exactly this price. Asking twice leads back to the same page."""
    if currency.upper() in CRYPTO:
        raise BadRequest("this price cannot be paid by card")
    if amount_minor < min_topup(currency):
        raise BadRequest(f"the smallest card payment is {format_minor(min_topup(currency), currency)}: pay from your wallet")
    w = ledger.get_or_create(db, "pool", PREFIX + purpose, currency)
    ledger.lock_wallets(db, w.id)  # two clicks at once: one page
    again = db.execute(select(Checkout).where(
        Checkout.wallet_id == w.id, Checkout.payer_user_id == payer_user_id, Checkout.status == "pending",
        Checkout.amount_minor == amount_minor, Checkout.url != "", Checkout.created_at >= utcnow() - REUSE)
        .order_by(Checkout.created_at.desc()).limit(1)).scalar_one_or_none()
    if again is not None:
        return checkout_dict(again)
    limit_open_checkouts(db, payer_user_id)
    return create_checkout(db, w.id, payer_user_id, amount_minor, "card", description=description)


def order_paid(db: Session, c: Checkout) -> None:
    """checkout.py, once per payment: tell the module that sells the thing."""
    w = ledger.get_wallet(db, c.wallet_id)
    if is_order(w):
        _offer(db, c)


def _offer(db: Session, c: Checkout) -> None:
    """After commit and in its own transaction, so the seller's row locks never wait inside a webhook's."""
    sideeffects.enqueue(db, OFFER, {"checkout_id": c.id}, key=f"{OFFER}:{c.id}")


@sideeffects.handler(OFFER, isolated=True)
def _publish(db: Session, payload: dict) -> None:
    c = db.get(Checkout, str(payload.get("checkout_id", "")), populate_existing=True)
    if c is None or c.status != "paid" or c.refund_requested_at is not None or c.dispute_state in ("open", "lost"):
        return  # contested money buys nothing: the bank decides first
    w = ledger.get_wallet(db, c.wallet_id)
    if payments_paused(db):
        raise sideeffects.Held()
    events.publish(db, "payments.order_paid", {"purpose": purpose_of(w), "wallet_id": w.id, "checkout_id": c.id,
                                               "payer_user_id": c.payer_user_id, "amount_minor": c.amount_minor})


def tell_dispute(db: Session, c: Checkout) -> None:
    """After commit and in its own transaction, like `_offer`: the module that sold the thing hears where the bank's case
    stands. It reads the state of that moment, so messages in the wrong order end at the right answer."""
    sideeffects.enqueue(db, DISPUTE, {"checkout_id": c.id}, key=f"{DISPUTE}:{c.id}:{c.dispute_state}")


@sideeffects.handler(DISPUTE, isolated=True)
def _publish_dispute(db: Session, payload: dict) -> None:
    c = db.get(Checkout, str(payload.get("checkout_id", "")), populate_existing=True)
    if c is None or not c.dispute_state:
        return
    w = ledger.get_wallet(db, c.wallet_id)
    events.publish(db, "payments.order_disputed", {"purpose": purpose_of(w), "wallet_id": w.id, "checkout_id": c.id,
                                                   "payer_user_id": c.payer_user_id, "state": c.dispute_state})


def refund_order(db: Session, purpose: str) -> int:
    """Send every payment of this order that was not used back to its card, and close pages that are still open. Returns
    the amount on its way back. A payment under dispute stays where it is: the card network decides that one."""
    total = 0
    for w in _wallets(db, purpose):
        ledger.lock_wallets(db, w.id)
        left = ledger.balance(db, w.id) - _returning(db, w.id)
        rows = db.execute(select(Checkout).where(Checkout.wallet_id == w.id).order_by(
            Checkout.created_at.desc(), Checkout.id).with_for_update().execution_options(populate_existing=True)).scalars().all()
        for c in rows:
            if c.status == "pending" and c.provider_ref:
                sideeffects.enqueue(db, CLOSE, {"checkout_id": c.id}, key=f"{CLOSE}:{c.id}")
            kept = kept_minor(c)
            if c.status != "paid" or c.refund_requested_at is not None or c.dispute_state in ("open", "lost") \
                    or not 0 < kept <= left:
                continue
            c.refund_requested_at = utcnow()
            left -= kept
            total += kept
            _ask(db, c)
    db.flush()
    return total


def close_pages(db: Session, purpose: str) -> None:
    """The thing was paid another way: nobody should pay for it a second time."""
    for w in _wallets(db, purpose):
        for cid in db.execute(select(Checkout.id).where(Checkout.wallet_id == w.id, Checkout.status == "pending",
                                                        Checkout.provider_ref != "")).scalars():
            sideeffects.enqueue(db, CLOSE, {"checkout_id": cid}, key=f"{CLOSE}:{cid}")


def ask_again(db: Session, c: Checkout) -> None:
    """Staff: the refund failed at the partner; ask for a new one."""
    _ask(db, c)


def _ask(db: Session, c: Checkout) -> None:
    sideeffects.enqueue(db, REFUND, {"checkout_id": c.id}, key=f"{REFUND}:{c.id}")


@sideeffects.handler(CLOSE, isolated=True)
def _close(db: Session, payload: dict) -> None:
    """Best effort: a page the partner no longer closes was just paid, and its payment is sent back when it arrives."""
    c = db.get(Checkout, str(payload.get("checkout_id", "")), populate_existing=True)
    if c is None or c.status != "pending":
        return
    ref, provider = c.provider_ref, c.provider
    try:
        get_provider(provider).expire_checkout(ref)
    except Exception as exc:  # noqa: BLE001 - refused or unreachable: reconciliation settles it
        log.info("payments: page of checkout %s not closed (%s)", c.id, type(exc).__name__)
        return
    c = db.execute(select(Checkout).where(Checkout.id == c.id).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one()
    if c.status == "pending":
        c.status = "expired"  # a payment that still arrives is credited, and then used or sent back


@sideeffects.handler(REFUND, isolated=True)
def _refund(db: Session, payload: dict) -> None:
    """Ask the partner for the refund, then debit the ledger through the webhook inbox (once per checkout). Always the
    whole payment: the partner cannot be made to return it twice, whatever is retried."""
    c = db.execute(select(Checkout).where(Checkout.id == str(payload.get("checkout_id", ""))).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    if c is None or c.status != "paid" or c.refund_requested_at is None:
        return
    if payments_paused(db):
        raise sideeffects.Held()
    amount = kept_minor(c)
    if amount <= 0 or c.dispute_state in ("open", "lost"):
        return
    if refundfail.undecided(db, [c.id]):
        return  # the last refund did not arrive: staff decide how it goes on
    cumulative, again = int(c.refunded_minor or 0) + amount, refundfail.attempt(db, c.id).replace(":", "-")
    get_provider(c.provider).refund(provider_ref=c.payment_ref or c.provider_ref, amount_minor=amount,
                                    idempotency_key=f"agora-order-refund-{c.id}-{cumulative}{again}")
    eid = f"order-refund:{c.id}:{cumulative}{again}"
    q = select(WebhookInbox).where(WebhookInbox.provider == c.provider, WebhookInbox.event_id == eid)
    row = db.execute(q).scalar_one_or_none()
    if row is None:
        row = WebhookInbox(provider=c.provider, event_id=eid, kind="refunded", raw_type="order_refund", checkout_id=c.id,
                           provider_ref=c.provider_ref[:200], amount_minor=cumulative, currency=c.currency,
                           status="pending", result="", attempts=0, received_at=utcnow())
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            row = db.execute(q).scalar_one()
    sideeffects.checkpoint(db)  # what the partner did is on record before anything else happens
    inbox.process(db, row.id)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def settle_orders(db: Session, now: datetime | None = None) -> dict:
    """Worker: paid orders nobody used are offered again, and sent back after a day. Refunds that got stuck are asked for
    again once a day."""
    from agora.jobs import each_item

    now = now or utcnow()
    held = (select(LedgerEntry.wallet_id).join(Wallet, Wallet.id == LedgerEntry.wallet_id)
            .where(Wallet.owner_kind == "pool", Wallet.owner_id.startswith(PREFIX, autoescape=True))
            .group_by(LedgerEntry.wallet_id).having(func.sum(LedgerEntry.amount_minor) > 0).limit(500))
    out = {"offered": 0, "returned": 0, "asked_again": 0}
    if payments_paused(db):
        return out
    for wid in db.execute(held).scalars().all():
        with each_item(db, f"payments order {wid}"):
            w = ledger.get_wallet(db, wid)
            rows = db.execute(select(Checkout).where(Checkout.wallet_id == wid, Checkout.status == "paid")
                              .order_by(Checkout.created_at.desc())).scalars().all()
            waiting = refundfail.undecided(db, [c.id for c in rows])
            for c in rows:
                if c.id in waiting:
                    continue
                if c.refund_requested_at is not None and _aware(c.refund_requested_at) <= now - ASK_AGAIN and kept_minor(c) > 0:
                    c.refund_requested_at = now
                    _ask(db, c)
                    out["asked_again"] += 1
            fresh = [c for c in rows if c.refund_requested_at is None and kept_minor(c) > 0]
            if not fresh or ledger.balance(db, wid) - _returning(db, wid) <= 0:
                continue
            if max(_aware(c.updated_at) for c in fresh) <= now - UNUSED_AFTER:
                out["returned"] += bool(refund_order(db, purpose_of(w) or ""))
            else:
                _offer(db, fresh[0])
                out["offered"] += 1
    return out
