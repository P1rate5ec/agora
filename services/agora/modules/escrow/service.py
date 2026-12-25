"""Deal lifecycle: create, propose, sign, fund, deliver, cancel. Settlement lives in settlement.py.

State machine (deal): draft -> proposed -> accepted -> funded -> in_progress -> released -> closed
                      (funded|in_progress) -> disputed -> closed (refunded/split by resolution)
                      (draft|proposed|accepted) -> cancelled
Every transition checks who is acting and is idempotent (same idem key, or already in the target state).
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.ids import utcnow

from . import compliance
from .base import (  # noqa: F401 - re-exported: callers use service.record, service.role_of, ...
    CONDITIONS,
    HEX64,
    PURPOSES,
    _aware,
    _blocked,
    _expect,
    _is_group_admin,
    _notify,
    already_done,
    arbiter_deal_ids,
    get_deal,
    get_milestone,
    milestones,
    record,
    require_role,
    role_of,
)
from .creation import create_deal  # noqa: F401 - re-exported
from .keys import key_mode, refresh_address, set_pubkey, third_pubkey  # noqa: F401 - re-exported
from .models import EscrowDeal, EscrowMilestone
from .providers import get_card_provider


def propose(db: Session, deal_id: str, user_id: str) -> EscrowDeal:
    deal = get_deal(db, deal_id)
    require_role(db, deal, user_id)
    if deal.state == "proposed":
        return deal
    _expect(deal, "draft")
    if user_id != deal.created_by:
        raise Forbidden("only the creator can propose a draft")
    record(db, deal, user_id, "proposed", "proposed")
    other = deal.seller_id if user_id != deal.seller_id else deal.buyer_id
    _notify(db, other, "escrow_proposed", "New escrow deal proposed", deal)
    return deal


def sign(db: Session, deal_id: str, user_id: str) -> EscrowDeal:
    """Each side signs the terms (route uses require_human). Both signatures -> accepted."""
    deal = get_deal(db, deal_id)
    role = require_role(db, deal, user_id)
    if deal.state == "accepted" or (deal.state == "proposed" and getattr(deal, f"{role}_signed_at")):
        return deal
    _expect(deal, "proposed")
    setattr(deal, f"{role}_signed_at", utcnow())
    record(db, deal, user_id, "signed", None, role=role)
    if deal.buyer_signed_at and deal.seller_signed_at:
        compliance.check_limits(db, deal)
        record(db, deal, user_id, "accepted", "accepted")
    return deal


def onboard_seller(db: Session, deal_id: str, user_id: str, country: str, return_url: str,
                   refresh_url: str) -> dict:
    """Card deals: the seller gets (or reuses) a connected account at the partner, with manual payouts, so the
    buyer's payment lands in the SELLER's balance (payment on acceptance). Returns the hosted onboarding link."""
    deal = get_deal(db, deal_id)
    require_role(db, deal, user_id, "seller")
    if deal.rail != "card":
        raise BadRequest("only card deals use a payment-partner account")
    _expect(deal, "draft", "proposed", "accepted")
    prov = get_card_provider()
    if not hasattr(prov, "onboard_seller"):
        raise Conflict("this payment partner has no seller onboarding")
    known = deal.seller_account or db.execute(
        select(EscrowDeal.seller_account).where(EscrowDeal.seller_id == user_id, EscrowDeal.seller_account.is_not(None),
                                                EscrowDeal.provider == getattr(prov, "name", None)).limit(1)
    ).scalar_one_or_none()
    from agora.core.models import User

    user = db.get(User, user_id)
    out = prov.onboard_seller(user_id, getattr(user, "email", None), country, return_url, refresh_url,
                              f"onboard:{user_id}", account=known)
    deal.seller_account, deal.provider = out["account"], getattr(prov, "name", "card")
    record(db, deal, user_id, "seller_account_set", None)
    return {"deal_id": deal.id, "account": out["account"], "onboarding_url": out.get("onboarding_url")}


def cancel(db: Session, deal_id: str, user_id: str, reason: str = "") -> EscrowDeal:
    deal = get_deal(db, deal_id)
    require_role(db, deal, user_id)
    if deal.state == "cancelled":
        return deal
    _expect(deal, "draft", "proposed", "accepted")  # never after funding: use a dispute or mutual refund
    record(db, deal, user_id, "cancelled", "cancelled", reason=reason[:500])
    return deal


# --- work ------------------------------------------------------------------------------------------
def start(db: Session, deal_id: str, user_id: str) -> EscrowDeal:
    deal = get_deal(db, deal_id)
    require_role(db, deal, user_id, "seller")
    if deal.state == "in_progress":
        return deal
    _expect(deal, "funded")
    record(db, deal, user_id, "started", "in_progress")
    return deal


def deliver(db: Session, deal_id: str, milestone_id: str, user_id: str, file_hashes: list[str] | None = None,
            seal_id: str | None = None, note: str = "") -> EscrowMilestone:
    deal = get_deal(db, deal_id)
    require_role(db, deal, user_id, "seller")
    ms = get_milestone(db, deal, milestone_id)
    if ms.state == "delivered":
        return ms
    _expect(deal, "funded", "in_progress")
    if ms.state != "pending":
        raise Conflict(f"milestone is {ms.state}")
    hashes = [h.lower() for h in (file_hashes or [])]
    if any(not HEX64.match(h) for h in hashes):
        raise BadRequest("file hashes must be SHA-256 hex digests")
    if ms.condition == "deadline" and ms.deadline and utcnow() > _aware(ms.deadline):
        raise Conflict("the milestone deadline has passed")
    if deal.state == "funded":
        record(db, deal, user_id, "started", "in_progress")
    ms.evidence = {"sha256": hashes, "seal_id": seal_id, "note": note[:2000], "delivered_at": utcnow().isoformat(),
                   "seller_signoff": True}
    ms.state = "delivered"
    record(db, deal, user_id, "delivered", None, milestone_id=ms.id)
    _notify(db, deal.buyer_id, "escrow_delivered", "A milestone was delivered", deal)
    return ms


from .funding import (  # noqa: F401 - re-exported: the funding steps live in funding.py
    _fund_from_group,
    card_webhook,
    check_chain_funding,
    fund,
    funding_key,
    funding_status,
    mark_funded,
)
