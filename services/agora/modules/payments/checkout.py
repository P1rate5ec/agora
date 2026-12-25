"""Hosted checkouts (wallet top-ups) and provider webhooks.

Flow: create Checkout row -> provider hosted page (web only) -> provider webhook "paid" -> credit the wallet
with idempotency key "checkout:<id>" (operation "checkout:<id>") -> mark any linked contribution paid.

Webhooks are stored in a durable inbox first (inbox.py, audit C5) and applied here by `apply_event`, which is
idempotent: duplicate, late and out-of-order events never post value twice. An event whose checkout is not
visible yet (its creating transaction has not committed) stays pending and is retried; the checkout's own commit
triggers a reconcile (side effect "payments.reconcile_checkout"), and the inbox worker retries the rest.
"""
from __future__ import annotations

import logging
from datetime import timedelta

import httpx
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events, sideeffects
from agora.core.config import get_settings
from agora.core.errors import BadRequest
from agora.core.ids import utcnow

from . import ledger, refundfail
from .currencies import CRYPTO, MAX_TOPUP_MINOR, min_topup
from .models import Checkout, WebhookInbox
from .providers import get_provider, method_mode, payments_settings, provider_for_method
from .returns import DISPUTE_KINDS, apply_dispute, apply_refund

log = logging.getLogger("agora.payments")

NOT_CUSTODY = ("Funds are held by the licensed payment partner (Stripe) or by the group's own BTCPay store, "
               "not by Agora. Top-ups happen on the web.")
MAX_OPEN_PER_HOUR = 20
UNAVAILABLE = "Top-ups are not set up on this server yet."
PARTNER_DOWN = "The payment partner could not open the payment page. Nothing was charged. Try again in a few minutes."


def create_checkout(db: Session, wallet_id: str, payer_user_id: str, amount_minor: int, method: str = "card",
                    contribution_id: str | None = None, description: str = "Agora wallet top-up") -> dict:
    """An amount below the partner's smallest payment is rounded up to it; the difference stays in the wallet."""
    from .killswitch import require_payments_open

    require_payments_open(db)
    ledger._check_amount(amount_minor)
    if amount_minor > MAX_TOPUP_MINOR:
        raise BadRequest("amount above the per-checkout limit")
    if method not in ("card", "crypto"):
        raise BadRequest("method must be card or crypto")
    w = ledger.get_wallet(db, wallet_id)
    if method == "card" and w.currency in CRYPTO:
        raise BadRequest("this wallet is in bitcoin: pay with crypto")
    if method_mode(method) == "unavailable":
        raise HTTPException(status_code=503, detail=UNAVAILABLE)
    amount_minor = max(amount_minor, min_topup(w.currency))
    provider_name = provider_for_method(method)
    provider = get_provider(provider_name)
    c = Checkout(wallet_id=w.id, payer_user_id=payer_user_id, amount_minor=amount_minor, currency=w.currency,
                 method=method, provider=provider_name, contribution_id=contribution_id)
    db.add(c)
    db.flush()
    base = get_settings().public_base_url.rstrip("/")
    s = payments_settings()
    try:
        res = provider.create_checkout(
            checkout_id=c.id, amount_minor=amount_minor, currency=w.currency, description=description,
            success_url=base + _with_checkout(s.success_path, c.id), cancel_url=base + _with_checkout(s.cancel_path, c.id),
            metadata={"agora_checkout_id": c.id, "agora_wallet_id": w.id},
        )
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:  # refused, unreachable, or an odd answer
        log.error("payments: %s could not open a checkout (%s)", provider_name, type(exc).__name__)
        raise HTTPException(status_code=503, detail=PARTNER_DOWN) from exc
    c.provider_ref, c.url = res.provider_ref, res.url
    db.flush()
    # A webhook that raced this (still uncommitted) transaction is waiting in the inbox: apply it after commit.
    sideeffects.enqueue(db, "payments.reconcile_checkout", {"checkout_id": c.id}, key=f"payments:reconcile:{c.id}")
    return checkout_dict(c)


def limit_open_checkouts(db: Session, user_id: str) -> None:
    """Routes only: one person cannot open payment pages at the partner without end."""
    n = db.execute(select(func.count()).select_from(Checkout).where(
        Checkout.payer_user_id == user_id, Checkout.status == "pending",
        Checkout.created_at >= utcnow() - timedelta(hours=1))).scalar_one()
    if n >= MAX_OPEN_PER_HOUR:
        raise HTTPException(status_code=429, detail="You have many unfinished payments open. Finish or cancel one first.")


def _with_checkout(path: str, checkout_id: str) -> str:
    return f"{path}{'&' if '?' in path else '?'}checkout={checkout_id}"


def checkout_dict(c: Checkout) -> dict:
    return {"checkout_id": c.id, "wallet_id": c.wallet_id, "amount_minor": c.amount_minor, "currency": c.currency,
            "method": c.method, "provider": c.provider, "url": c.url, "status": c.status,
            "contribution_id": c.contribution_id, "simulated": c.provider == "fake"}


def _find(db: Session, ev: WebhookInbox) -> Checkout | None:
    """The event's checkout, row-locked (Postgres) so concurrent events for one checkout apply one at a time."""
    if ev.checkout_id:
        c = db.execute(select(Checkout).where(Checkout.id == ev.checkout_id).with_for_update()
                       .execution_options(populate_existing=True)).scalar_one_or_none()
        if c is not None and c.provider == ev.provider:
            return c
    for col, value in ((Checkout.provider_ref, ev.provider_ref), (Checkout.payment_ref, ev.payment_ref)):
        if value:
            c = db.execute(select(Checkout).where(Checkout.provider == ev.provider, col == value).order_by(Checkout.id)
                           .limit(1).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
            if c is not None:
                return c
    return None


def apply_event(db: Session, ev: WebhookInbox) -> str | None:
    """Apply one stored webhook. Returns the outcome, or None when it cannot be applied YET (retry later):
    unknown checkout (possibly still being committed), or a refund that arrived before its payment."""
    c = _find(db, ev)
    if c is None:
        ev.last_error = "unknown_checkout"
        log.warning("payments webhook for unknown checkout (provider=%s, inbox=%s); will retry", ev.provider, ev.id)
        return None
    if ev.kind == "paid":
        return _mark_paid(db, c, ev)
    if ev.kind == "expired":
        return _mark_expired(db, c, ev)
    if ev.kind == "refunded":
        return apply_refund(db, c, ev)
    if ev.kind == refundfail.KIND:
        return refundfail.apply(db, c, ev)
    if ev.kind in DISPUTE_KINDS:
        return apply_dispute(db, c, ev)
    return c.status


def _mark_expired(db: Session, c: Checkout, ev: WebhookInbox) -> str:
    if c.status == "pending":
        c.status = "expired"  # a later "paid" still credits: money that arrived is recorded
        db.flush()
        if ev.detail == "partially_paid":  # some money reached the store, less than asked: staff decide
            return "partially_paid"
    elif ev.detail == "invalid" and c.status == "paid":
        return "invalid_after_paid"  # credited, and the store now says the payment does not count
    return c.status


def _provider_hold(db: Session, c: Checkout) -> str | None:
    """Reconciliation asked the provider and found the payment disputed or returned (staff decide): a paid webhook that
    turns up later was sent before that and must not credit it."""
    return db.execute(select(WebhookInbox.result).where(
        WebhookInbox.provider == c.provider, WebhookInbox.checkout_id == c.id, WebhookInbox.raw_type == "reconcile",
        WebhookInbox.kind == "paid", WebhookInbox.status.in_(("held", "ignored")),
        WebhookInbox.result.in_(("disputed", "refunded_at_provider"))).limit(1)).scalar_one_or_none()


def _mark_paid(db: Session, c: Checkout, ev: WebhookInbox) -> str:
    # Trust only our stored amount (SEC-001). A provider-reported amount that differs (underpayment, overpayment) or
    # another currency is not credited: the inbox holds the event for staff review (status "held").
    amount = c.amount_minor
    if ev.amount_minor is not None and int(ev.amount_minor) != c.amount_minor:
        log.warning("payments webhook amount differs from checkout %s; not credited", c.id)
        return "amount_mismatch"
    if ev.currency and ev.currency.upper() != c.currency.upper():
        log.warning("payments webhook currency mismatch for checkout %s; not credited", c.id)
        return "currency_mismatch"
    if c.status != "paid" and ev.raw_type != "reconcile" and (hold := _provider_hold(db, c)):
        log.warning("payments webhook for checkout %s: reconciliation found it %s; not credited", c.id, hold)
        return hold
    if c.status == "refunded":
        return "refunded"  # a late/duplicate "paid" after the refund: already credited and debited once
    from .splits import lock_contribution, settle_from_checkout

    if c.contribution_id:  # lock order: checkout, contribution, wallet (as in splits)
        lock_contribution(db, c.contribution_id)
    first_time = c.status != "paid"
    if amount > 0:
        ledger.credit(db, c.wallet_id, amount, "wallet top-up", f"checkout:{c.id}", source=c.provider,
                      operation=f"checkout:{c.id}")
    c.status = "paid"
    c.payment_ref = c.payment_ref or (ev.payment_ref or "")
    db.flush()
    if first_time:
        settle_from_checkout(db, c)
        events.publish(db, "payments.topup_paid", {"wallet_id": c.wallet_id, "checkout_id": c.id,
                                                   "amount_minor": amount, "payer_user_id": c.payer_user_id})
        from .orders import order_paid
        from .service import check_wallet

        check_wallet(db, c.wallet_id)
        order_paid(db, c)
    return "paid"
