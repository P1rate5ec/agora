"""Who may see a wallet. Anyone else gets the same answer as for a wallet that does not exist."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.auth import Principal
from agora.core.errors import Forbidden, NotFound
from agora.modules.staffaudit import api as staffaudit

from .ledger import POOL_OWNER_ID
from .models import ContributionRequest, SplitPlan, Wallet

DEAL_POOL = "escrow_deal:"
NO_ACCESS = "no access to this wallet"


def _deal_party(db: Session, deal_id: str, user_id: str) -> bool:
    """Buyer, seller or named arbiter of the deal, as the escrow module sees it (it answers NotFound to anyone else).
    With escrow switched off, or on any error, nobody is a party."""
    try:
        from agora.modules.escrow import api as escrow

        escrow.deal_card(db, deal_id, user_id)
    except (ImportError, AttributeError, HTTPException):
        return False
    return True


def can_view(db: Session, w: Wallet, p: Principal) -> bool:
    """Group wallet: current members. Personal wallet: its owner. A deal's wallet: the people on that deal. Any other pool
    (fees, donations), and a deal's wallet for staff: a human admin, and the look is recorded in the staff audit log."""
    if w.owner_kind == "group":
        return groups.is_member(db, w.owner_id, p.user_id)
    if w.owner_kind == "user":
        return w.owner_id == p.user_id
    if w.owner_id.startswith(DEAL_POOL) and not p.is_agent and _deal_party(db, w.owner_id[len(DEAL_POOL):], p.user_id):
        return True
    if p.is_admin and not p.is_agent:
        staffaudit.record(db, p, "payments.pool_view", (), ("payments_wallet", w.id))
        return True
    return False


def viewable(db: Session, wallet_id: str, p: Principal) -> Wallet:
    w = db.get(Wallet, wallet_id)
    if w is None or not can_view(db, w, p):
        raise Forbidden(NO_ACCESS)
    return w


def payable(db: Session, wallet_id: str, p: Principal) -> Wallet:
    """Card top-ups go to one's own wallet, one's group's wallet or the pay-it-forward pool only: never into a deal's
    escrow wallet or the fee pool (money there comes from a ledger transfer)."""
    w = db.get(Wallet, wallet_id)
    if w is None or (w.owner_kind == "pool" and w.owner_id != POOL_OWNER_ID) or \
            (w.owner_kind != "pool" and not can_view(db, w, p)):
        raise Forbidden(NO_ACCESS)
    return w


def manageable(db: Session, wallet_id: str, p: Principal) -> Wallet:
    """One's own wallet, or a group's wallet for that group's admins."""
    w = db.get(Wallet, wallet_id)
    if w is None or w.owner_kind == "pool" or not can_view(db, w, p):
        raise Forbidden(NO_ACCESS)
    if w.owner_kind == "group":
        groups.require_group_admin(db, w.owner_id, p.user_id)
    return w


def member_contribution(db: Session, contribution_id: str, p: Principal) -> ContributionRequest:
    """The share, for a member of its group; 404 for everyone else (its existence is the group's business)."""
    r = db.get(ContributionRequest, contribution_id)
    if r is None or not groups.is_member(db, r.group_id, p.user_id):
        raise NotFound("contribution not found")
    return r


def admin_plan(db: Session, plan_id: str, p: Principal) -> SplitPlan:
    plan = db.get(SplitPlan, plan_id)
    if plan is None or not groups.is_member(db, plan.group_id, p.user_id):
        raise NotFound("plan not found")
    groups.require_group_admin(db, plan.group_id, p.user_id)
    return plan
