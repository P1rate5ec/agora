"""Split plans: who pays which part of a group's monthly amount.

Modes: single (one person pays), equal (every human member), custom (basis points summing to 10000).
Rounding: largest-remainder method, so the shares always add up to the exact total; ties go to the
earlier user in a stable (sorted user id) order.

Someone who left the group is never asked for money, and nobody else's share grows because of it: their part shows as
`uncovered_minor` until an admin changes the plan. A plan is active, paused (can be resumed) or cancelled (final).
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group

from . import currencies, ledger
from .models import ContributionRequest, SplitPlan, Wallet

MODES = {"single", "equal", "custom"}
TOTAL_BPS = 10_000
MAX_PLANS = 20
TERMS = ("mode", "monthly_amount_minor", "payer_user_id", "shares_bps")


def allocate(total_minor: int, weights: list[int]) -> list[int]:
    """Split `total_minor` by integer weights; result sums exactly to the total (largest remainder)."""
    if isinstance(total_minor, bool) or not isinstance(total_minor, int) or total_minor < 0:
        raise BadRequest("total must be a non-negative integer")
    if not weights or any((not isinstance(w, int)) or isinstance(w, bool) or w < 0 for w in weights):
        raise BadRequest("weights must be non-negative integers")
    wsum = sum(weights)
    if wsum <= 0:
        raise BadRequest("weights must not all be zero")
    base = [total_minor * w // wsum for w in weights]
    rems = [total_minor * w % wsum for w in weights]
    left = total_minor - sum(base)
    order = sorted(range(len(weights)), key=lambda i: (-rems[i], i))
    for i in order[:left]:
        base[i] += 1
    assert sum(base) == total_minor
    return base


def _shares(mode: str, total: int, payer: str | None, shares_bps: dict[str, int] | None, members: list[str]) -> dict[str, int]:
    """Every person's part, people who are no longer members included."""
    if mode == "single":
        return {payer: total} if payer else {}
    if mode == "equal":
        ids, weights = sorted(members), [1] * len(members)
    else:
        ids = sorted(shares_bps or {})
        weights = [int((shares_bps or {})[i]) for i in ids]
    return dict(zip(ids, allocate(total, weights), strict=True)) if ids else {}


def validate_plan(mode: str, monthly_amount_minor: int, payer_user_id: str | None, shares_bps: dict[str, int] | None,
                  member_ids: list[str]) -> None:
    if mode not in MODES:
        raise BadRequest("mode must be single, equal or custom")
    ledger._check_amount(monthly_amount_minor)
    members = set(member_ids)
    if mode == "single" and (not payer_user_id or payer_user_id not in members):
        raise BadRequest("single mode needs a payer who is a group member")
    if mode == "custom":
        shares = shares_bps or {}
        if not shares:
            raise BadRequest("custom mode needs shares_bps")
        if any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in shares.values()):
            raise BadRequest("each share must be a positive integer number of basis points")
        if sum(shares.values()) != TOTAL_BPS:
            raise BadRequest("shares_bps must sum to 10000")
        if not set(shares) <= members:
            raise BadRequest("every share holder must be a group member")
    parts = _shares(mode, monthly_amount_minor, payer_user_id, shares_bps, member_ids)
    if parts and max(parts.values()) > currencies.MAX_TOPUP_MINOR:
        raise BadRequest("one person's share is above the largest single payment")  # nobody could ever pay it


def _terms(db: Session, plan: SplitPlan) -> dict[str, int]:
    return _shares(plan.mode, plan.monthly_amount_minor, plan.payer_user_id, plan.shares_bps,
                   groups.member_ids(db, plan.group_id, humans_only=True))


def plan_amounts(db: Session, plan: SplitPlan) -> dict[str, int]:
    """Who owes what for one period of this plan: current human members only (see the module docstring)."""
    members = set(groups.member_ids(db, plan.group_id, humans_only=True))
    return {uid: amt for uid, amt in _terms(db, plan).items() if uid in members}


def status_of(p: SplitPlan) -> str:
    return "cancelled" if p.cancelled_at else ("active" if p.active else "paused")


def group_open(db: Session, group_id: str) -> bool:
    g = db.get(Group, group_id)
    return g is not None and g.status != "archived"


def next_charge(db: Session, p: SplitPlan, today: date | None = None) -> str | None:
    """When the next shares are asked for: today when this month has not been opened yet, else the 1st of next month."""
    if status_of(p) != "active" or not group_open(db, p.group_id):
        return None
    today = today or utcnow().date()
    opened = db.execute(select(ContributionRequest.id).where(
        ContributionRequest.plan_id == p.id, ContributionRequest.period == today.strftime("%Y-%m")).limit(1)).first()
    if not opened:
        return today.isoformat()
    return date(today.year + today.month // 12, today.month % 12 + 1, 1).isoformat()


def plan_dict(db: Session, p: SplitPlan) -> dict:
    status = status_of(p)
    amounts = plan_amounts(db, p) if status != "cancelled" else {}
    left = sorted(set(_terms(db, p)) - set(amounts)) if status != "cancelled" else []
    w = db.get(Wallet, p.wallet_id)
    return {"plan_id": p.id, "group_id": p.group_id, "wallet_id": p.wallet_id, "name": p.name, "mode": p.mode,
            "monthly_amount_minor": p.monthly_amount_minor, "currency": w.currency if w else "USD",
            "payer_user_id": p.payer_user_id, "shares_bps": dict(p.shares_bps or {}), "active": status == "active",
            "status": status, "amounts": amounts, "left_member_ids": left, "created_by": p.created_by,
            "uncovered_minor": p.monthly_amount_minor - sum(amounts.values()) if status != "cancelled" else 0,
            "next_charge_date": next_charge(db, p), "created_at": p.created_at.isoformat()}


def preview(db: Session, group_id: str, mode: str, monthly_amount_minor: int, payer_user_id: str | None = None,
            shares_bps: dict[str, int] | None = None, currency: str = "USD", name: str = "") -> dict:
    """What each person would pay, exactly as `create_plan` would compute it. Raises the same errors; stores nothing."""
    currency = currencies.clean(currency)
    members = groups.member_ids(db, group_id, humans_only=True)
    validate_plan(mode, monthly_amount_minor, payer_user_id, shares_bps, members)
    amounts = _shares(mode, monthly_amount_minor, payer_user_id, shares_bps, members)
    small = currencies.min_topup(currency)
    return {"amounts": amounts, "total_minor": sum(amounts.values()), "currency": currency,
            "next_charge_date": utcnow().date().isoformat(), "min_payment_minor": small,
            "below_minimum": sorted(u for u, a in amounts.items() if a < small)}


def create_plan(db: Session, group_id: str, created_by: str, mode: str, monthly_amount_minor: int,
                payer_user_id: str | None = None, shares_bps: dict[str, int] | None = None,
                name: str = "Monthly contribution", currency: str = "USD") -> SplitPlan:
    currency = currencies.clean(currency)
    if not group_open(db, group_id):
        raise Conflict("this group is archived")
    validate_plan(mode, monthly_amount_minor, payer_user_id, shares_bps, groups.member_ids(db, group_id, humans_only=True))
    running = db.execute(select(func.count()).select_from(SplitPlan).where(
        SplitPlan.group_id == group_id, SplitPlan.cancelled_at.is_(None))).scalar_one()
    if running >= MAX_PLANS:
        raise Conflict("this group already has the most plans it can have: cancel one first")
    w = ledger.get_or_create(db, "group", group_id, currency)
    p = SplitPlan(group_id=group_id, wallet_id=w.id, name=(name or "").strip()[:200] or "Monthly contribution", mode=mode,
                  monthly_amount_minor=monthly_amount_minor, payer_user_id=payer_user_id if mode == "single" else None,
                  shares_bps=dict(shares_bps or {}) if mode == "custom" else {}, created_by=created_by)
    db.add(p)
    db.flush()
    return p


def get_plan(db: Session, plan_id: str) -> SplitPlan:
    p = db.get(SplitPlan, plan_id)
    if p is None:
        raise NotFound("plan not found")
    return p


def check_change(db: Session, plan: SplitPlan, changes: dict) -> dict:
    """Validate a change without applying it; returns it without empty (None) entries. New terms, and resuming, need a
    valid split; pausing and renaming never do (a plan whose payer has left can always be stopped)."""
    if plan.cancelled_at:
        raise Conflict("this plan was cancelled: set up a new one")
    changes = {k: v for k, v in changes.items() if v is not None}
    if any(k in changes for k in TERMS) or (changes.get("active") and not plan.active):
        validate_plan(changes.get("mode", plan.mode), changes.get("monthly_amount_minor", plan.monthly_amount_minor),
                      changes.get("payer_user_id", plan.payer_user_id), changes.get("shares_bps", plan.shares_bps),
                      groups.member_ids(db, plan.group_id, humans_only=True))
    if changes.get("active") and not group_open(db, plan.group_id):
        raise Conflict("this group is archived")
    return changes


def update_plan(db: Session, plan: SplitPlan, changes: dict) -> SplitPlan:
    """Shares already asked for keep their amount; new terms count from the next month that opens."""
    changes = check_change(db, plan, changes)
    if any(k in changes for k in TERMS):
        plan.mode = changes.get("mode", plan.mode)
        plan.monthly_amount_minor = changes.get("monthly_amount_minor", plan.monthly_amount_minor)
        payer, shares = changes.get("payer_user_id", plan.payer_user_id), changes.get("shares_bps", plan.shares_bps)
        plan.payer_user_id = payer if plan.mode == "single" else None
        plan.shares_bps = dict(shares or {}) if plan.mode == "custom" else {}
    if str(changes.get("name") or "").strip():
        plan.name = str(changes["name"]).strip()[:200]
    if "active" in changes:
        plan.active = bool(changes["active"])
    db.flush()
    return plan
