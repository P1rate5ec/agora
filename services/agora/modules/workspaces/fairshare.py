"""Sharing the bill by actual usage, sponsors and the pay-it-forward pool.

All amounts are integers (minor units). The bill is split from the reported units themselves with the largest-remainder
method, so shares always add up exactly; basis points (10000 = 100%) are only for showing percentages. Agora records
and moves ledger entries through `payments.api`; it never holds funds (processors do) and gives no financial advice.
Sponsors and the pool ship behind `AGORA_FLAG_WORKSPACE_SPONSORS` (OFF: money movement between users needs legal
review: FINTRAC/RPAA).
"""
from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.notify import notify
from agora.modules.moderation import api as moderation

from . import states
from .access import enabled
from .billing import ensure_wallet
from .costs import member_shares, split_exact
from .models import Sponsorship, UsageReport, Workspace
from .states import audit

__all__ = ["split_exact"]
BP = 10_000
MAX_UNITS = 2_000_000_000  # the column is a 32-bit integer
BILLED_STATES = ("active", "low_balance", "grace", "paused", "provisioning", "awaiting_funds")


def sponsors_enabled() -> bool:
    return enabled("sponsors")


def shares_bp(usage: dict[str, int]) -> dict[str, int]:
    """Usage units -> basis points summing to exactly 10000."""
    if any(not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= MAX_UNITS for v in usage.values()):
        raise BadRequest("usage units must be whole numbers from 0")
    return split_exact(BP, usage)


def record_usage(db: Session, ws: Workspace, actor_id: str, usage: dict[str, int], period: int | None = None) -> dict:
    """The usage of one billing period. A new report replaces the period's old one as a whole."""
    groups.require_group_admin(db, ws.group_id, actor_id)
    if not usage or not set(usage) <= set(states.members(db, ws.group_id)):
        raise BadRequest("usage may only name current human members")
    shares = shares_bp(usage)  # validates
    period = ws.billing_period if period is None else period
    if not 0 <= period <= ws.billing_period:
        raise BadRequest("usage can be reported up to the current period")
    states.lock(db, ws)
    db.execute(delete(UsageReport).where(UsageReport.workspace_id == ws.id, UsageReport.period == period))
    db.add_all([UsageReport(workspace_id=ws.id, period=period, user_id=uid, units=n) for uid, n in usage.items()])
    audit(db, ws, "usage_recorded", actor_id, {"period": period, "members": len(usage)})
    db.flush()
    return {"period": period, "shares_bp": shares}


def latest_usage(db: Session, ws: Workspace) -> tuple[int | None, dict[str, int]]:
    """The newest report, current members only."""
    period = db.scalar(select(func.max(UsageReport.period)).where(UsageReport.workspace_id == ws.id))
    if period is None:
        return None, {}
    current = states.members(db, ws.group_id)
    rows = db.scalars(select(UsageReport).where(UsageReport.workspace_id == ws.id, UsageReport.period == period))
    return period, {r.user_id: r.units for r in rows if r.user_id in current}


def usage_view(db: Session, ws: Workspace) -> dict:
    period, usage = latest_usage(db, ws)
    return {"period": period, "usage": usage, "shares_bp": shares_bp(usage) if sum(usage.values()) else {},
            "note": "Shares follow actual usage. They are a suggestion for who pays what; Agora does not hold funds."}


# ---- sponsors ------------------------------------------------------------------------------------------

def _payments():
    from agora.modules.payments import api as payments

    return payments


def _amount(value: int, what: str = "amount") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= 100_000_000:
        raise BadRequest(f"{what} must be a positive integer")
    return value


def add_sponsorship(db: Session, ws: Workspace, sponsor_id: str, beneficiary_id: str,
                    max_monthly_minor: int) -> Sponsorship:
    groups.require_member(db, ws.group_id, sponsor_id)
    if ws.provider == "own_server" or ws.state not in BILLED_STATES:
        raise Conflict("this workspace has no bill to help with")
    if beneficiary_id not in states.members(db, ws.group_id) or (
            beneficiary_id != sponsor_id and moderation.is_blocked(db, sponsor_id, beneficiary_id)):
        raise BadRequest("the beneficiary must be a member")
    if beneficiary_id == sponsor_id:
        raise BadRequest("you already pay your own share")
    _amount(max_monthly_minor, "cap")
    states.lock(db, ws)
    s = db.scalars(select(Sponsorship).where(
        Sponsorship.workspace_id == ws.id, Sponsorship.sponsor_user_id == sponsor_id,
        Sponsorship.beneficiary_user_id == beneficiary_id, Sponsorship.active.is_(True))).first()
    if s is not None:  # one per pair: a new amount replaces the old one
        s.max_monthly_minor = max_monthly_minor
    else:
        s = Sponsorship(workspace_id=ws.id, sponsor_user_id=sponsor_id, beneficiary_user_id=beneficiary_id,
                        max_monthly_minor=max_monthly_minor)
        db.add(s)
    db.flush()
    audit(db, ws, "sponsorship_added", sponsor_id, {"sponsorship_id": s.id, "cap": max_monthly_minor})
    notify(db, beneficiary_id, "workspaces.sponsored", "Someone helps with your share",
           "A member offered to cover your share of the workspace costs. The workspace page shows it.",
           {"workspace_id": ws.id, "group_id": ws.group_id})
    return s


def list_sponsorships(db: Session, ws: Workspace, user_id: str) -> list[dict]:
    """Admins see all of them (they settle the bill); others only the ones they give or get."""
    admin = groups.require_member(db, ws.group_id, user_id).role == "admin"
    rows = db.scalars(select(Sponsorship).where(Sponsorship.workspace_id == ws.id, Sponsorship.active.is_(True))
                      .order_by(Sponsorship.created_at, Sponsorship.id))
    return [{"id": s.id, "sponsor_user_id": s.sponsor_user_id, "beneficiary_user_id": s.beneficiary_user_id,
             "max_monthly_minor": s.max_monthly_minor, "can_stop": admin or s.sponsor_user_id == user_id}
            for s in rows if admin or user_id in (s.sponsor_user_id, s.beneficiary_user_id)]


def revoke_sponsorship(db: Session, ws: Workspace, sponsorship_id: str, actor_id: str) -> None:
    s = db.get(Sponsorship, sponsorship_id)
    admin = groups.require_member(db, ws.group_id, actor_id).role == "admin"
    if s is None or s.workspace_id != ws.id or not (admin or actor_id in (s.sponsor_user_id, s.beneficiary_user_id)):
        raise NotFound("sponsorship not found")
    if not s.active:
        return
    s.active = False
    audit(db, ws, "sponsorship_revoked", actor_id, {"sponsorship_id": s.id})
    db.flush()


def settle_sponsors(db: Session, ws: Workspace, actor_id: str) -> list[dict]:
    """Move each active sponsor's cover into the group wallet, once per period: at most the sponsor's cap, and all
    sponsors of one person together never more than that person's share."""
    groups.require_group_admin(db, ws.group_id, actor_id)
    if ws.provider == "own_server" or ws.state not in BILLED_STATES:
        raise Conflict("this workspace has no bill to help with")
    states.lock(db, ws)
    gw = ensure_wallet(db, ws)
    if gw is None:
        raise Conflict("payments are not available")
    pay, current, left = _payments(), states.members(db, ws.group_id), member_shares(db, ws)
    out = []
    for s in db.scalars(select(Sponsorship).where(Sponsorship.workspace_id == ws.id, Sponsorship.active.is_(True))
                        .order_by(Sponsorship.created_at, Sponsorship.id)):
        if s.beneficiary_user_id not in current or s.sponsor_user_id not in current:
            continue  # someone left: nothing to cover, nobody to charge
        amount = min(left.get(s.beneficiary_user_id, 0), s.max_monthly_minor)
        if amount <= 0:
            continue
        sw = pay.get_or_create_wallet(db, "user", s.sponsor_user_id, ws.currency)["wallet_id"]
        key = f"workspace:{ws.id}:sponsor:{ws.billing_period}:{s.id}"
        ok = bool(pay.transfer_between_wallets(db, sw, gw, amount, f"Sponsor cover for workspace {ws.id[:8]}", key))
        if ok:
            left[s.beneficiary_user_id] -= amount
        else:
            notify(db, s.sponsor_user_id, "workspaces.sponsor_failed", "Your workspace support was not paid",
                   "Your wallet does not cover the amount you offered. Top it up or stop the support.",
                   {"workspace_id": ws.id, "group_id": ws.group_id})
        out.append({"sponsorship_id": s.id, "amount_minor": amount, "ok": ok})
        audit(db, ws, "sponsor_settled", actor_id, {"sponsorship_id": s.id, "amount_minor": amount, "ok": ok})
    db.flush()
    return out


# ---- pay-it-forward pool -------------------------------------------------------------------------------

def pool_wallet(db: Session, currency: str = "USD") -> str:
    return _payments().get_or_create_wallet(db, "pool", "workspaces", currency)["wallet_id"]


def pool_donate(db: Session, user_id: str, amount_minor: int, currency: str = "USD",
                request_id: str | None = None) -> bool:
    """`request_id`: the caller's own id for this donation; sending it twice donates once."""
    import uuid

    _amount(amount_minor)
    pay = _payments()
    uw = pay.get_or_create_wallet(db, "user", user_id, currency)["wallet_id"]
    return bool(pay.transfer_between_wallets(db, uw, pool_wallet(db, currency), amount_minor,
                                             "Donation to the workspace pay-it-forward pool",
                                             f"workspace-pool:donate:{user_id}:{request_id or uuid.uuid4().hex}"))


def pool_grant(db: Session, ws: Workspace, staff_id: str, amount_minor: int, reason: str) -> bool:
    """A human reviewer (staff) grants pool money to a group's wallet, once per period. Agora does not decide who
    qualifies."""
    _amount(amount_minor)
    if ws.provider == "own_server" or ws.state not in BILLED_STATES:
        raise Conflict("this workspace has no bill to help with")
    gw = ensure_wallet(db, ws)
    if gw is None:
        raise Conflict("payments are not available")
    key = f"workspace-pool:grant:{ws.id}:{ws.billing_period}"
    ok = bool(_payments().transfer_between_wallets(db, pool_wallet(db, ws.currency), gw, amount_minor,
                                                   "Pay-it-forward grant", key))
    audit(db, ws, "pool_grant", None, {"amount_minor": amount_minor, "ok": ok})  # the reviewer is in the staff log
    db.flush()
    return ok
