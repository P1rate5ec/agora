"""Monthly contribution requests (shares) of split plans: opening a month, paying, waiving, reminding.

A share is open, paid, waived (an admin let it go) or cancelled (the person left, or the plan was cancelled).
`paid_via` says what settled it, so a refund of exactly that payment opens it again. The plans are in plans.py.
Lock order everywhere: plan, checkout, contribution, wallets.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import ledger
from .models import Checkout, ContributionRequest, SplitPlan, Wallet
from .plans import (  # noqa: F401  (re-exported: the plan half of this module)
    MODES,
    TOTAL_BPS,
    allocate,
    create_plan,
    get_plan,
    group_open,
    plan_amounts,
    plan_dict,
    status_of,
    update_plan,
    validate_plan,
)

MAX_REMINDERS = 3
REMINDER_GAP = timedelta(days=5)


# ---- opening a month

def check_period(period: str | None, now: datetime | None = None) -> str:
    """This month, last month or next month: a typo must not ask people for money in the year 9999."""
    now = now or utcnow()
    this = now.strftime("%Y-%m")
    if not period:
        return this
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
        raise BadRequest("period must be YYYY-MM")
    y, m = int(period[:4]), int(period[5:])
    if abs((y * 12 + m) - (now.year * 12 + now.month)) > 1:
        raise BadRequest("only last month, this month and next month can be opened")
    return period


def open_period(db: Session, plan: SplitPlan, period: str) -> int:
    """Create this period's contribution requests, all at once and only once: someone who joins after the month was
    opened is asked from the next month (asking them now would collect more than the monthly amount)."""
    plan = db.execute(select(SplitPlan).where(SplitPlan.id == plan.id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one()
    if status_of(plan) != "active" or not group_open(db, plan.group_id):
        return 0
    if db.execute(select(ContributionRequest.id).where(ContributionRequest.plan_id == plan.id,
                                                       ContributionRequest.period == period).limit(1)).first():
        return 0
    rows = [ContributionRequest(plan_id=plan.id, group_id=plan.group_id, wallet_id=plan.wallet_id, period=period,
                                user_id=uid, amount_minor=amt) for uid, amt in plan_amounts(db, plan).items() if amt > 0]
    try:
        with db.begin_nested():
            db.add_all(rows)
            db.flush()
    except IntegrityError:  # another worker opened the same month first
        return 0
    return len(rows)


def open_period_for_all(db: Session, period: str) -> int:
    from agora.jobs import each_item

    ids = db.execute(select(SplitPlan.id).where(SplitPlan.active.is_(True), SplitPlan.cancelled_at.is_(None))
                     .order_by(SplitPlan.id)).scalars().all()
    total = 0
    for pid in ids:
        with each_item(db, f"payments open {pid} {period}"):  # one broken plan never stops the others
            p = db.get(SplitPlan, pid)
            total += open_period(db, p, period) if p else 0
    return total


# ---- reading

def contribution_dict(r: ContributionRequest, currency: str | None = None, plan_name: str | None = None) -> dict:
    return {"contribution_id": r.id, "plan_id": r.plan_id, "group_id": r.group_id, "wallet_id": r.wallet_id,
            "period": r.period, "user_id": r.user_id, "amount_minor": r.amount_minor, "status": r.status,
            "paid_by": r.paid_by, "paid_at": r.paid_at.isoformat() if r.paid_at else None,
            "pool_requested": r.pool_requested_at is not None and r.status == "open",
            **({"currency": currency} if currency else {}), **({"plan_name": plan_name} if plan_name else {})}


def contribution_dicts(db: Session, rows: list[ContributionRequest]) -> list[dict]:
    """Rows with their currency and plan name (two queries, however many rows)."""
    cur = dict(db.execute(select(Wallet.id, Wallet.currency).where(Wallet.id.in_({r.wallet_id for r in rows}))).all())
    names = dict(db.execute(select(SplitPlan.id, SplitPlan.name).where(SplitPlan.id.in_({r.plan_id for r in rows})))
                 .all())
    return [contribution_dict(r, cur.get(r.wallet_id, "USD"), names.get(r.plan_id)) for r in rows]


def contributions(db: Session, group_id: str, period: str | None = None, limit: int = 1000) -> list[ContributionRequest]:
    stmt = select(ContributionRequest).where(ContributionRequest.group_id == group_id)
    if period:
        stmt = stmt.where(ContributionRequest.period == period)
    return list(db.execute(stmt.order_by(ContributionRequest.period.desc(), ContributionRequest.user_id)
                           .limit(limit)).scalars().all())


def owed_by(db: Session, user_id: str) -> list[ContributionRequest]:
    """A person's own open shares in the groups they are in, oldest month first."""
    rows = db.execute(select(ContributionRequest).where(
        ContributionRequest.user_id == user_id, ContributionRequest.status == "open")
        .order_by(ContributionRequest.period, ContributionRequest.id).limit(200)).scalars().all()
    return [r for r in rows if groups.is_member(db, r.group_id, user_id)]


def get_contribution(db: Session, contribution_id: str) -> ContributionRequest:
    r = db.get(ContributionRequest, contribution_id)
    if r is None:
        raise NotFound("contribution not found")
    return r


def lock_contribution(db: Session, contribution_id: str) -> ContributionRequest | None:
    """The share, row-locked and read fresh: two ways of paying it at once settle it one after the other."""
    return db.execute(select(ContributionRequest).where(ContributionRequest.id == contribution_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def _lock_open(db: Session, contribution_id: str) -> ContributionRequest:
    r = lock_contribution(db, contribution_id)
    if r is None:
        raise NotFound("contribution not found")
    if r.status != "open":
        raise Conflict("this share is already settled")
    return r


# ---- settling a share

def mark_contribution_paid(db: Session, contribution_id: str, paid_by: str, via: str = "") -> None:
    r = lock_contribution(db, contribution_id)
    if r is None or r.status != "open":
        return  # already paid: extra money simply stays in the group wallet
    r.status, r.paid_by, r.paid_at, r.paid_via = "paid", paid_by, utcnow(), via[:80]
    r.pool_requested_by = r.pool_requested_at = None
    db.flush()
    if paid_by != r.user_id:
        notify(db, r.user_id, "payments.share_sponsored", "Someone paid your share",
               "Your contribution for this month was covered.", {"contribution_id": r.id, "group_id": r.group_id})


def settle_from_checkout(db: Session, c: Checkout) -> None:
    """A paid checkout settles the share it was opened for, if the money that is still there covers it."""
    from .returns import kept_minor

    if not c.contribution_id:
        return
    r = lock_contribution(db, c.contribution_id)
    if r is not None and kept_minor(c) >= r.amount_minor:
        mark_contribution_paid(db, r.id, paid_by=c.payer_user_id, via=f"checkout:{c.id}")


def reopen_from_checkout(db: Session, c: Checkout) -> None:
    """All money of the checkout that settled this share went back: the share is open again."""
    r = lock_contribution(db, c.contribution_id) if c.contribution_id else None
    if r is None or r.status != "paid" or r.paid_via != f"checkout:{c.id}":
        return  # settled another way (pool, a wallet, a second payment): nothing to reopen
    here = groups.is_member(db, r.group_id, r.user_id)
    r.status, r.paid_by, r.paid_at, r.paid_via = ("open" if here else "cancelled"), None, None, ""
    db.flush()
    if here:
        notify(db, r.user_id, "payments.contribution_due", "Your share is open again",
               "The payment for it was returned. Open the group's wallet on the web to pay it.",
               {"contribution_id": r.id, "group_id": r.group_id, "amount_minor": r.amount_minor, "period": r.period})


def cover_from_pool(db: Session, contribution_id: str, pool_wallet_id: str) -> bool:
    """Pay a share from the pay-it-forward pool. False if the pool cannot cover it."""
    from .killswitch import require_payments_open

    require_payments_open(db)
    r = _lock_open(db, contribution_id)
    return _pay_by_transfer(db, r, pool_wallet_id, "pay-it-forward pool", f"pool:{r.id}", "pool", "pool")


def pay_from_wallet(db: Session, contribution_id: str, payer_id: str) -> bool:
    """Pay a share (one's own, or another member's) from the payer's personal wallet. False if it holds too little."""
    from .killswitch import require_payments_open

    require_payments_open(db)
    r = _lock_open(db, contribution_id)
    src = ledger.get_or_create(db, "user", payer_id, ledger.get_wallet(db, r.wallet_id).currency)
    return _pay_by_transfer(db, r, src.id, f"share for {r.period}", f"share:{r.id}", payer_id, f"wallet:{src.id}")


def _pay_by_transfer(db: Session, r: ContributionRequest, src: str, memo: str, key: str, paid_by: str, via: str) -> bool:
    if not ledger.transfer(db, src, r.wallet_id, r.amount_minor, memo, key, operation=f"contribution:{r.id}"):
        return False
    mark_contribution_paid(db, r.id, paid_by=paid_by, via=via)
    from .service import check_wallet

    check_wallet(db, src)
    check_wallet(db, r.wallet_id)
    return True


def waive(db: Session, contribution_id: str, by: str) -> ContributionRequest:
    r = _lock_open(db, contribution_id)
    r.status, r.pool_requested_by, r.pool_requested_at = "waived", None, None
    db.flush()
    if by != r.user_id:
        notify(db, r.user_id, "payments.share_waived", "You do not need to pay this share",
               "A group admin waived your contribution for this month.", {"contribution_id": r.id, "group_id": r.group_id})
    return r


def cancel_open(db: Session, *where) -> int:
    """Cancel every open share matching `where` (someone left, a plan or a group was closed)."""
    res = db.execute(update(ContributionRequest).where(ContributionRequest.status == "open", *where)
                     .values(status="cancelled", pool_requested_by=None, pool_requested_at=None)
                     .execution_options(synchronize_session="fetch"))
    return int(res.rowcount or 0)


def cancel_plan(db: Session, plan: SplitPlan) -> SplitPlan:
    """Final: no new months, and shares nobody has paid yet are no longer asked for. Paid ones stay as they are."""
    if plan.cancelled_at is None:
        plan.active, plan.cancelled_at = False, utcnow()
        db.flush()
        cancel_open(db, ContributionRequest.plan_id == plan.id)
    return plan


# ---- reminders

def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def send_reminders(db: Session, period: str, now: datetime | None = None, group_id: str | None = None) -> int:
    """Ask for each open share when it opens and then at most every five days, three times in all. Nobody is asked for a
    paused or cancelled plan, in an archived group, or after leaving."""
    now = now or utcnow()
    stmt = (select(ContributionRequest).join(SplitPlan, SplitPlan.id == ContributionRequest.plan_id).where(
        ContributionRequest.period == period, ContributionRequest.status == "open", SplitPlan.active.is_(True),
        SplitPlan.cancelled_at.is_(None), ContributionRequest.reminders_sent < MAX_REMINDERS))
    if group_id:
        stmt = stmt.where(ContributionRequest.group_id == group_id)
    sent, open_group = 0, {}
    for r in db.execute(stmt).scalars().all():
        if r.last_reminded_at and _aware(now) - _aware(r.last_reminded_at) < REMINDER_GAP:
            continue
        if r.group_id not in open_group:
            open_group[r.group_id] = group_open(db, r.group_id)
        if not open_group[r.group_id] or not groups.is_member(db, r.group_id, r.user_id):
            continue
        notify(db, r.user_id, "payments.contribution_due", "Your group contribution is due",
               "Open the group's wallet on the web to pay your share.",
               {"contribution_id": r.id, "group_id": r.group_id, "amount_minor": r.amount_minor, "period": period})
        r.reminders_sent, r.last_reminded_at = r.reminders_sent + 1, now
        sent += 1
    db.flush()
    return sent
