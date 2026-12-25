"""Deal lifecycle: create, propose, sign, fund, deliver, cancel. Settlement lives in settlement.py.

State machine (deal): draft -> proposed -> accepted -> funded -> in_progress -> released -> closed
                      (funded|in_progress) -> disputed -> closed (refunded/split by resolution)
                      (draft|proposed|accepted) -> cancelled
Every transition checks who is acting and is idempotent (same idem key, or already in the target state).
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.ids import utcnow

from . import compliance, holds, spends, terms, titlemove
from .base import (  # noqa: F401 - re-exported: callers use service.record, service.role_of, ...
    CONDITIONS,
    HEX64,
    OTHER,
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
    locked,
    milestones,
    record,
    require_people,
    require_role,
    role_of,
    tell,
)
from .creation import create_deal  # noqa: F401 - re-exported
from .keys import (  # noqa: F401 - re-exported
    key_mode,
    refresh_address,
    set_payout_address,
    set_pubkey,
    third_pubkey,
)
from .models import EscrowDeal, EscrowEvent
from .providers import get_card_provider


def propose(db: Session, deal_id: str, user_id: str) -> EscrowDeal:
    deal, role = locked(db, deal_id, user_id)
    if deal.state == "proposed":
        return deal
    _expect(deal, "draft")
    drafted_for_me = (deal.meta or {}).get("initiated_by_agent") == deal.created_by
    if user_id != deal.created_by and not drafted_for_me and not (deal.buyer_group_id and role == "buyer"):
        raise Forbidden("only the creator can propose a draft")
    require_people(db, deal)
    since = utcnow() - timedelta(days=1)
    sent = db.scalar(select(func.count()).select_from(EscrowEvent).where(
        EscrowEvent.actor_id == user_id, EscrowEvent.action == "proposed", EscrowEvent.created_at >= since)) or 0
    if sent >= compliance.get_config().max_proposals_per_day:
        raise Conflict("you proposed many deals today; try again tomorrow")
    record(db, deal, user_id, "proposed", "proposed")
    tell(db, deal, (OTHER[role],), "escrow_proposed", "Someone proposed a deal to you", but=user_id)
    return deal


def sign(db: Session, deal_id: str, user_id: str, terms_digest: str | None = None) -> EscrowDeal:
    """Each side signs the terms (route uses require_human). Both signatures -> accepted. `terms_digest`: the
    version the signer's screen showed; a signature on an outdated version is refused."""
    deal, role = locked(db, deal_id, user_id)  # two people signing at once are served one after the other
    if deal.state == "accepted" or (deal.state == "proposed" and getattr(deal, f"{role}_signed_at")):
        return deal
    _expect(deal, "proposed")
    require_people(db, deal)
    if role == "seller":
        titlemove.require_held(db, deal)
    terms.note_signature(db, deal, role, terms_digest)
    setattr(deal, f"{role}_signed_at", utcnow())
    record(db, deal, user_id, "signed", None, role=role)
    if deal.buyer_signed_at and deal.seller_signed_at:
        compliance.check_limits(db, deal)
        record(db, deal, user_id, "accepted", "accepted")
        tell(db, deal, ("buyer", "seller"), "escrow_accepted", "Both sides signed a deal", but=user_id)
    else:
        tell(db, deal, (OTHER[role],), "escrow_signed", "The other side signed a deal", but=user_id)
    return deal


def onboard_seller(db: Session, deal_id: str, user_id: str, country: str, return_url: str,
                   refresh_url: str) -> dict:
    """Card deals: the seller gets (or reuses) a connected account at the partner, with manual payouts, so the
    buyer's payment lands in the SELLER's balance (payment on acceptance). Returns the hosted onboarding link."""
    deal, _role = locked(db, deal_id, user_id, "seller")
    if deal.rail != "card" or deal.buyer_group_id:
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
    if deal.hold_ref and out["account"] != deal.seller_account:
        holds.retire_hold(db, deal, user_id)  # a payment page that pays into another account must not be used
    deal.seller_account, deal.provider = out["account"], getattr(prov, "name", "card")
    record(db, deal, user_id, "seller_account_set", None)
    return {"deal_id": deal.id, "account": out["account"], "onboarding_url": out.get("onboarding_url")}


def cancel(db: Session, deal_id: str, user_id: str | None, reason: str = "") -> EscrowDeal:
    """Either side, any time before the money is in. An open card payment is closed (money that still arrives goes
    back); coins that reach the Bitcoin address of a cancelled deal go back with `spends.recover`.
    `user_id=None`: the feature that made the deal ends it (its own flow is over), never a route."""
    from .payout import lock_deal

    deal = lock_deal(db, get_deal(db, deal_id).id) if user_id is None else locked(db, deal_id, user_id)[0]
    if deal.state == "cancelled":
        return deal
    _expect(deal, "draft", "proposed", "accepted")  # never after funding: use an agreement (agreement.py) or a dispute
    if (deal.meta or {}).get("deposit_address"):
        try:
            paid = spends.deposited(deal, 0) >= deal.total_minor
        except RuntimeError as exc:
            raise Conflict("the Bitcoin node cannot be reached right now; try again later") from exc
        if paid:
            raise Conflict("the deposit has already arrived; check the deposit, then agree on a refund together")
    _cancel(db, deal, user_id, reason)
    return deal


def cancel_draft(db: Session, deal_id: str, actor_id: str) -> EscrowDeal:
    """End a draft nobody has proposed yet. Only a side of the deal; Conflict from the moment it was proposed, so a
    feature that cleans up its own draft can never end something the other side is already reading or signing."""
    deal, _role = locked(db, deal_id, actor_id)
    if deal.state == "cancelled":
        return deal
    _expect(deal, "draft")
    _cancel(db, deal, actor_id, "")
    return deal


def _cancel(db: Session, deal: EscrowDeal, actor: str | None, reason: str) -> None:
    was_draft = deal.state == "draft"
    holds.retire_hold(db, deal, actor)
    record(db, deal, actor, "cancelled", "cancelled", reason=reason[:500])
    if not was_draft:
        tell(db, deal, ("buyer", "seller", "arbiter"), "escrow_cancelled", "A deal was cancelled", but=actor)


# --- work ------------------------------------------------------------------------------------------
def start(db: Session, deal_id: str, user_id: str) -> EscrowDeal:
    deal, _role = locked(db, deal_id, user_id, "seller")
    if deal.state == "in_progress":
        return deal
    _expect(deal, "funded")
    record(db, deal, user_id, "started", "in_progress")
    return deal


from .delivery import deliver, request_changes  # noqa: F401 - re-exported
from .funding import (  # noqa: F401 - re-exported: the funding steps live in funding.py
    _fund_from_group,
    card_webhook,
    check_chain_funding,
    fund,
    funding_key,
    funding_status,
    mark_funded,
)
