"""Functions other modules (workspaces, escrow, ...) may call. Amounts are integer minor units.

Wallets record funds held by a licensed partner (Stripe) or the group's own BTCPay store; Agora holds no funds.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import checkout as _checkout
from . import ledger
from .killswitch import require_payments_open
from .ledger import IdempotencyConflict  # noqa: F401  (re-exported for callers)
from .models import Checkout, ContributionRequest, SplitPlan, Wallet


def _process_webhook_inbox(db: Session, now: datetime | None = None) -> dict:
    from .inbox import process_pending

    return process_pending(db, now)


def _reconcile_checkouts(db: Session, now: datetime | None = None) -> dict:
    from .reconcile import reconcile_pending

    return reconcile_pending(db, now)


def _settle_orders(db: Session, now: datetime | None = None) -> dict:
    from .orders import settle_orders

    return settle_orders(db, now)


# Worker: retry pending provider webhooks (audit C5; dead-lettered after the retry window), and ask the provider
# about checkouts whose webhook never arrived.
PERIODIC_JOBS = [("payments.process_webhook_inbox", _process_webhook_inbox, 60),
                 ("payments.reconcile_checkouts", _reconcile_checkouts, 600),
                 ("payments.settle_orders", _settle_orders, 600)]


def get_or_create_wallet(db: Session, owner_kind: str, owner_id: str, currency: str = "USD") -> dict:
    """owner_kind: "group" | "user" | "pool". Returns {"wallet_id","balance_minor","currency"}."""
    w = ledger.get_or_create(db, owner_kind, owner_id, currency)
    return {"wallet_id": w.id, "balance_minor": ledger.balance(db, w.id), "currency": w.currency}


def wallet_balance(db: Session, wallet_id: str) -> int:
    ledger.get_wallet(db, wallet_id)
    return ledger.balance(db, wallet_id)


def charge_wallet(db: Session, wallet_id: str, amount_minor: int, memo: str, idempotency_key: str,
                  operation: str | None = None) -> bool:
    """Record a payment out of the wallet. False if the balance is insufficient (nothing recorded).
    The SAME request again (key, wallet, amount, currency, memo, operation) -> True, no second charge.
    The key (or `operation`, "<type>:<id>": at most one charge per owning operation) reused for a different
    request -> IdempotencyConflict (HTTP 409), never a silent success. Namespace keys with your own ids.
    Non-positive or non-integer amounts -> HTTP 400 (BadRequest). HTTP 503 while the "payments" kill switch is on."""
    require_payments_open(db)
    ok = ledger.charge(db, wallet_id, amount_minor, memo, idempotency_key, operation=operation)
    if ok:
        from .service import check_wallet

        check_wallet(db, wallet_id)
    return ok


def charge_wallet_result(db: Session, wallet_id: str, amount_minor: int, memo: str, idempotency_key: str,
                         operation: str | None = None) -> dict:
    """charge_wallet with the evidence: {"ok", "replayed", "transaction_id", "entry_ids"}. On a replay the ids are
    the ORIGINAL balanced ledger rows of that charge; ok=False (no ids) if the balance is insufficient."""
    require_payments_open(db)
    res = ledger.charge_result(db, wallet_id, amount_minor, memo, idempotency_key, operation=operation)
    if res.ok and not res.replayed:
        from .service import check_wallet

        check_wallet(db, wallet_id)
    return res.as_dict()


def credit_wallet(db: Session, wallet_id: str, amount_minor: int, memo: str, idempotency_key: str,
                  source: str = "manual", operation: str | None = None) -> None:
    """Record funds arriving at the custodian for this wallet. Idempotent for the same request; the key reused
    for a different request (other wallet, amount, memo, ...) -> IdempotencyConflict (HTTP 409)."""
    ledger.credit(db, wallet_id, amount_minor, memo, idempotency_key, source=source, operation=operation)
    from .service import check_wallet

    check_wallet(db, wallet_id)


def transfer_between_wallets(db: Session, from_wallet_id: str, to_wallet_id: str, amount_minor: int, memo: str,
                             idempotency_key: str, operation: str | None = None) -> bool:
    """Move recorded funds between wallets (e.g. escrow or sponsor pool). False if insufficient.
    Same idempotency rules as charge_wallet. HTTP 503 while the "payments" kill switch is on."""
    require_payments_open(db)
    ok = ledger.transfer(db, from_wallet_id, to_wallet_id, amount_minor, memo, idempotency_key, operation=operation)
    if ok:
        from .service import check_wallet

        check_wallet(db, from_wallet_id)
        check_wallet(db, to_wallet_id)
    return ok


def create_checkout(db: Session, wallet_id: str, payer_user_id: str, amount_minor: int, method: str = "card") -> dict:
    """Start a hosted checkout (web only). Returns {"checkout_id","url","status",...}.
    The wallet is credited only when the provider's signed webhook says it was paid."""
    return _checkout.create_checkout(db, wallet_id, payer_user_id, amount_minor, method)


def card_available() -> bool:
    """Whether a card payment page can be opened on this server at all."""
    from .orders import card_available as _available

    return _available()


def pay_once(db: Session, purpose: str, payer_user_id: str, amount_minor: int, currency: str, description: str) -> dict:
    """A one-off card payment of exactly `amount_minor` for one thing (`purpose` = "<module>:<id>"), without a balance.
    Returns the checkout (as create_checkout). When it is paid, `payments.order_paid` {purpose, wallet_id, checkout_id,
    payer_user_id} is published, possibly more than once: charge `wallet_id` with your own key and deliver, or refund_order."""
    from . import orders

    require_payments_open(db)
    return orders.pay_once(db, purpose, payer_user_id, amount_minor, currency, description)


def order_available(db: Session, purpose: str, currency: str) -> dict | None:
    """{"wallet_id", "available_minor"}: money paid for this order and not used or sent back yet."""
    from . import orders

    return orders.available(db, purpose, currency)


def order_pending(db: Session, purpose: str, payer_user_id: str) -> dict | None:
    """The payer's still open payment page for this order."""
    from . import orders

    return orders.pending(db, purpose, payer_user_id)


def refund_order(db: Session, purpose: str) -> int:
    """Send every unused payment of this order back to its card and close open pages. Returns the amount on its way."""
    from . import orders

    return orders.refund_order(db, purpose)


def close_order_pages(db: Session, purpose: str) -> None:
    """The thing was paid another way: close the payment pages that are still open for it."""
    from . import orders

    orders.close_pages(db, purpose)


def require_web(client: str | None, user_agent: str | None = None) -> None:
    """403 for the phone app (`X-Agora-Client` ios | android | mobile, or its User-Agent): payments start on the website."""
    from . import webonly

    webonly.check(webonly.client_of(client, user_agent))


def set_low_balance(db: Session, wallet_id: str, threshold_minor: int, grace_days: int = 7) -> None:
    """Configure low-balance detection (workspaces: threshold = next monthly bill)."""
    from .service import set_low_balance as _set

    _set(db, wallet_id, threshold_minor, grace_days)


def export_user_data(db: Session, user_id: str) -> dict:
    """Everything payments holds about a user (GDPR export): complete, never cut off at a page size."""
    from .statement import page, topup_dict

    def entries(wallet_id: str) -> list[dict]:
        out, cursor = [], None
        while True:
            p = page(db, wallet_id, cursor=cursor, limit=200)
            out += p["entries"]
            cursor = p["next_cursor"]
            if cursor is None:
                return out

    wallets = db.execute(select(Wallet).where(Wallet.owner_kind == "user", Wallet.owner_id == user_id)).scalars().all()
    checkouts = db.execute(select(Checkout).where(Checkout.payer_user_id == user_id)
                           .order_by(Checkout.created_at)).scalars().all()
    contribs = db.execute(select(ContributionRequest).where(
        or_(ContributionRequest.user_id == user_id, ContributionRequest.paid_by == user_id))).scalars().all()
    plans = db.execute(select(SplitPlan).where(SplitPlan.created_by == user_id)).scalars().all()
    return {
        "wallets": [{**ledger.wallet_dict(db, w), "ledger": entries(w.id)} for w in wallets],
        "checkouts": [{k: v for k, v in topup_dict(c, user_id, False).items() if k != "url"} for c in checkouts],
        "contributions": [{"id": r.id, "group_id": r.group_id, "period": r.period, "amount_minor": r.amount_minor,
                           "status": r.status, "for_user": r.user_id == user_id, "paid_by_me": r.paid_by == user_id}
                          for r in contribs],
        "plans_created": [{"id": p.id, "group_id": p.group_id, "name": p.name, "mode": p.mode,
                           "monthly_amount_minor": p.monthly_amount_minor} for p in plans],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    """user.deleted: financial records are kept (who paid what, by id only); open shares are cancelled."""
    from .lifecycle import account_deleted

    account_deleted(db, user_id)
