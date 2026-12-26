"""A refund the partner had accepted did not arrive (closed card, bank refused it): the partner has the money again.

The wallet gets back what the refund took out of it, once per refund, the payer is told, and the event stays `held` for
staff until a person decides (`decide`):
- `retry`: a one-off payment (orders.py) is sent back to its card again, as a new refund with its own key.
- `paid_by_hand`: staff returned the money another way (for example a bank transfer): the wallet is debited for it.
- `dismiss`: a top-up only: the money stays in the wallet it had topped up.
Until then the money of a one-off payment is not used, offered or sent anywhere by itself."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import ledger
from .currencies import format_minor
from .models import Checkout, LedgerTransaction, Wallet, WebhookInbox

KIND = RESULT = "refund_failed"


def _op(checkout_id: str, refund_id: str = "") -> str:
    return f"refundfail:{checkout_id}:{refund_id}"[:120]


def attempt(db: Session, checkout_id: str) -> str:
    """"" for the first refund of a payment, ":r1" after one failed: a new refund never shares a key with an old one."""
    n = db.scalar(select(func.count()).select_from(LedgerTransaction).where(
        LedgerTransaction.kind == "credit", LedgerTransaction.operation.startswith(_op(checkout_id), autoescape=True))) or 0
    return f":r{n}" if n else ""


def undecided(db: Session, checkout_ids: list[str]) -> set[str]:
    """Checkouts whose failed refund waits for staff."""
    if not checkout_ids:
        return set()
    return set(db.execute(select(WebhookInbox.checkout_id).where(
        WebhookInbox.kind == KIND, WebhookInbox.status == "held", WebhookInbox.checkout_id.in_(checkout_ids))).scalars())


def apply(db: Session, c: Checkout, ev: WebhookInbox) -> str | None:
    from .orders import is_order
    from .service import check_wallet
    from .splits import settle_from_checkout

    refund_id = (ev.detail or "").partition(":")[0]
    if not refund_id:
        return "refund_state_unknown"
    ev.checkout_id = c.id  # found by its payment: staff and `undecided` look for it here
    op = _op(c.id, refund_id)
    if ledger.posted(db, "credit", op) is not None:
        return RESULT if ev.status == "held" else "refund_failed_again"  # the partner repeats itself: nothing new
    amount = int(ev.amount_minor) if ev.amount_minor is not None else int(c.refunded_minor or 0)
    if c.status not in ("paid", "refunded") or not c.refunded_minor:
        ev.last_error = "refund_failed_before_refund"
        return None  # out of order: the refund itself has not been told yet
    if ev.currency and ev.currency.upper() != c.currency.upper():
        return "currency_mismatch"
    if not 0 < amount <= int(c.refunded_minor):
        return "amount_mismatch"
    ledger.credit(db, c.wallet_id, amount, "refund did not arrive", op, source=c.provider, operation=op)
    c.refunded_minor, c.status = int(c.refunded_minor) - amount, "paid"
    db.flush()
    settle_from_checkout(db, c)
    check_wallet(db, c.wallet_id)
    order = is_order(ledger.get_wallet(db, c.wallet_id))
    if order and c.refund_requested_at is None:
        c.refund_requested_at = utcnow()  # somebody sent it back: it must not buy anything after all
    where = ("Agora staff will sort it out with you; the money is safe with the payment partner." if order
             else "The money is back in the wallet, and Agora staff will look at it.")
    notify(db, c.payer_user_id, "payments.refund_failed", "A refund did not arrive",
           f"Your bank did not accept {format_minor(amount, c.currency)}. {where}",
           {"checkout_id": c.id, "wallet_id": c.wallet_id})
    _tell_staff(db)
    return RESULT


def _tell_staff(db: Session) -> None:
    for uid in db.execute(select(User.id).where(User.is_admin.is_(True), User.is_agent.is_(False),
                                                User.status == "active")).scalars().all():
        notify(db, uid, "payments.staff_refund_failed", "A refund did not arrive",
               "Open Payments in the feature queues to send it again or settle it by hand.", {"link": "/feature-queues"})


def choices(db: Session, row: WebhookInbox) -> dict[str, list[str]]:
    """For the staff list: what `decide` would accept for this row; nothing for any other message."""
    if row.kind != KIND or row.status != "held" or row.result != RESULT:
        return {}
    from .orders import is_order

    c = db.get(Checkout, row.checkout_id)
    order = c is not None and is_order(ledger.get_wallet(db, c.wallet_id))
    return {"choices": ["retry", "paid_by_hand"] if order else ["dismiss", "paid_by_hand"]}


def decide(db: Session, row: WebhookInbox, action: str, note: str) -> WebhookInbox:
    """`row` is locked and held."""
    from . import orders

    c = db.execute(select(Checkout).where(Checkout.id == row.checkout_id).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one()
    w = db.get(Wallet, c.wallet_id)
    order = w is not None and orders.is_order(w)
    amount = int(row.amount_minor or 0) or c.amount_minor
    if action == "retry":
        if not order:
            raise BadRequest("the money is back in the wallet: refund it at the partner again, or dismiss this")
        c.refund_requested_at = utcnow()
        orders.ask_again(db, c)
        result = "refund_asked_again"
    elif action == "paid_by_hand":
        if amount + int(c.refunded_minor or 0) + int(c.disputed_minor or 0) > c.amount_minor:
            raise Conflict("this payment went back another way in the meantime")
        op = f"refund:{c.id}:hand:{row.id}"
        ledger.refund_debit(db, c.wallet_id, amount, "refund settled by hand", op, source=c.provider, operation=op)
        c.refunded_minor = int(c.refunded_minor or 0) + amount
        c.status = "refunded" if c.refunded_minor >= c.amount_minor else c.status
        result = "refund_paid_by_hand"
    elif action == "dismiss":
        if order:
            raise BadRequest("this money belongs to the person who paid: send it again, or return it by hand")
        result = "refund_kept_in_wallet"
    else:
        raise BadRequest("a failed refund can be sent again, settled by hand, or dismissed")
    row.status, row.result, row.last_error, row.processed_at = "processed", result, note[:200], utcnow()
    db.flush()
    if action == "paid_by_hand":
        from .splits import reopen_from_checkout

        if c.status == "refunded":
            reopen_from_checkout(db, c)
    return row
