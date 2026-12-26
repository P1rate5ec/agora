"""Funding: card hold, crypto deposit, group wallet (vote-bound) and the funded transition. Re-exported by
service.py (callers keep using `service.fund`, `service.mark_funded`, ...)."""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.ids import utcnow

from . import compliance, keys
from .base import _blocked, _expect, already_done, get_deal, locked, milestones, record, require_people, tell
from .models import EscrowDeal, EscrowMilestone
from .providers import get_card_provider

log = logging.getLogger("agora.escrow")


# --- funding ---------------------------------------------------------------------------------------
def funding_key(deal: EscrowDeal) -> str:
    """Server-only provider key for this deal's current funding attempt (Kimi repro #2: a caller's
    Idempotency-Key is never sent to a provider or the ledger, so reusing one across deals cannot cross them)."""
    n = int((deal.meta or {}).get("fund_attempt", 1))
    return f"fund:{deal.id}" if n == 1 else f"fund:{deal.id}:a{n}"


def kyc_ok(db: Session, deal: EscrowDeal) -> bool:
    """Larger deals need the partner's identity check of the seller. The partner reports it once per ACCOUNT, so a deal
    made later with the same account learns it from an earlier deal, or by asking the partner."""
    if deal.kyc_cleared or deal.provider == "group_wallet" or not compliance.kyc_required(deal):
        return True
    if deal.rail != "card" or not deal.seller_account:
        return False
    known = db.execute(select(EscrowDeal.id).where(EscrowDeal.seller_account == deal.seller_account,
                                                   EscrowDeal.kyc_cleared.is_(True)).limit(1)).first() is not None
    ask = getattr(get_card_provider(), "account_status", None)
    if not known and ask is not None:
        try:
            st = ask(deal.seller_account)
            known = bool(st.get("charges_enabled") and st.get("payouts_enabled"))
        except Exception:  # noqa: BLE001 - the partner is unreachable: not known yet
            log.warning("could not ask the partner about a seller account")
    deal.kyc_cleared = known
    return known


def deadline_of(deal: EscrowDeal, ms: EscrowMilestone) -> datetime | None:
    from .rules import _deadline

    return _deadline(deal, ms)


def _ready(db: Session, deal: EscrowDeal) -> None:
    """Everything that must hold before money is committed; each refusal says what to do."""
    from . import terms

    arb = (deal.meta or {}).get("arbiter")
    if arb and arb.get("status") != "accepted":
        raise Conflict("the named arbiter must accept the role before funding")
    require_people(db, deal)
    if deal.buyer_id and _blocked(db, deal.buyer_id, deal.seller_id):
        raise Conflict("one side of this deal blocked the other; cancel it")
    terms.require_signed(db, deal)
    compliance.check_limits(db, deal)


def _late_deadlines(db: Session, deal: EscrowDeal) -> None:
    """A step whose delivery date already passed would be refunded at once: refuse to take money for it."""
    now = utcnow()
    if any((d := deadline_of(deal, m)) is not None and d <= now for m in milestones(db, deal.id)):
        raise Conflict("a delivery deadline of this deal has already passed; change the terms first")


def fund(db: Session, deal_id: str, user_id: str, client: str | None = None, idem_key: str | None = None,
         vote_id: str | None = None) -> dict:
    """`idem_key` (client Idempotency-Key) is accepted for compatibility; funding is idempotent per deal and
    attempt with the server key `funding_key(deal)`. Called again while the payment is open, it returns the same
    payment page (or deposit address), so a buyer who closed the tab can go on."""
    from .killswitch import require_payments_open

    require_payments_open(db)
    deal, _role = locked(db, deal_id, user_id, "buyer")  # two concurrent fund calls of one deal serialise
    key = funding_key(deal)
    if deal.state in ("funded", "in_progress", "funding_held"):
        return funding_status(deal)
    _expect(deal, "accepted")
    compliance.check_checkout_client(client)
    _ready(db, deal)
    if deal.rail == "crypto" and compliance.kyc_required(deal) and not deal.kyc_cleared:
        raise Conflict("this amount needs an identity check by a partner first; crypto deals above the threshold "
                       "are not available yet")
    _late_deadlines(db, deal)
    if deal.buyer_group_id:
        return _fund_from_group(db, deal, user_id, vote_id, key)
    if deal.rail == "card":
        return _open_payment(db, deal, user_id, key)
    if not deal.address:
        raise Conflict("all three public keys (buyer, seller and the accepted arbiter) must be registered first")
    keys.require_payout_addresses(deal)
    if not already_done(db, deal.id, key):
        record(db, deal, user_id, "funding_started", None, idem_key=key)
        # from now on coins may be on their way: the keys, and with them this address, stay as they are
        deal.meta = {**(deal.meta or {}), "deposit_address": deal.address}
    return funding_status(deal)


def _open_payment(db: Session, deal: EscrowDeal, user_id: str, key: str) -> dict:
    from . import fees, holds

    prov = get_card_provider()
    hold = None
    if deal.hold_ref and hasattr(prov, "get_hold"):
        if holds.apply_if_paid(db, deal):  # paid already, the partner's message is late
            return funding_status(deal)
        hold = prov.get_hold(deal.hold_ref, deal.seller_account)
        if hold is not None and hold.get("status") in ("expired", "canceled", "cancelled"):
            holds.retire_hold(db, deal, user_id, close=False)  # the page timed out: a new one, under a new key
            key, hold = funding_key(deal), None
    if hold is None:
        fee = fees.fix_mode(db, deal, milestones(db, deal.id))
        try:
            hold = prov.create_hold(deal.id, deal.total_minor, deal.currency, key, seller_account=deal.seller_account,
                                    fee_minor=fee, return_url=_deal_page(deal))
        except ValueError as exc:  # e.g. the seller has not onboarded with the payment partner yet
            raise Conflict(str(exc)) from exc
        deal.provider, deal.hold_ref = getattr(prov, "name", "card"), hold["ref"]
        if fee:
            deal.meta = {**(deal.meta or {}), "hold_fees": {**((deal.meta or {}).get("hold_fees") or {}), hold["ref"]: fee}}
        if not already_done(db, deal.id, key):
            record(db, deal, user_id, "funding_started", None, idem_key=key, provider=deal.provider)
    out = funding_status(deal)
    out.update(checkout_url=hold.get("checkout_url"), client_secret=hold.get("client_secret"))
    return out


def _deal_page(deal: EscrowDeal) -> str:
    from agora.core.config import get_settings

    return f"{get_settings().public_base_url.rstrip('/')}/escrow/{deal.id}"


def _fund_from_group(db: Session, deal: EscrowDeal, user_id: str, vote_id: str | None, key: str) -> dict:
    """Kimi C2/C3: the vote must be a passed `escrow_fund` vote of this group on exactly these terms, used once;
    the money moves group wallet -> the deal's own escrow wallet on the internal ledger (never the card partner)."""
    from sqlalchemy.exc import IntegrityError

    from . import fundingvote, walletrail

    fundingvote.check_vote(db, deal, vote_id)
    try:
        with db.begin_nested():  # claim the vote first: the unique index refuses a second deal (race-safe)
            deal.group_vote_id, deal.provider = vote_id, "group_wallet"
            db.flush()
    except IntegrityError as exc:
        raise Forbidden("this vote already funded another deal") from exc
    walletrail.fund(db, deal)
    record(db, deal, user_id, "funded", "funded", idem_key=key, source="group_wallet", vote_id=vote_id)
    tell(db, deal, ("seller", "buyer"), "escrow_funded", "A deal is paid for: work can start")
    return funding_status(deal)


def mark_funded(db: Session, deal: EscrowDeal, source: str, amount_minor: int | None = None,
                reviewed: bool = False) -> EscrowDeal:
    """`reviewed=True`: staff accepted a held funding after checking it with the partner (H11)."""
    if deal.state in ("funded", "in_progress", "disputed", "released", "closed"):
        return deal
    _expect(deal, "accepted", "funding_held") if reviewed else _expect(deal, "accepted")
    if amount_minor is not None and amount_minor < deal.total_minor:
        raise Conflict("funding is below the deal total")
    record(db, deal, None, "funded", "funded", source=source)
    tell(db, deal, ("seller", "buyer"), "escrow_funded", "A deal is paid for: work can start")
    return deal


def card_webhook(db: Session, body: bytes, signature: str) -> dict:
    from .webhooks import card_webhook as handle

    return handle(db, body, signature)


def check_chain_funding(db: Session, deal_id: str, user_id: str) -> EscrowDeal:
    """Look at the deposit address. Funded once the full amount has the confirmations this server asks for; what was
    seen so far is kept in `meta.deposit` so the screen can say "seen, waiting" or how much is missing."""
    from . import spends

    get_deal(db, deal_id)
    deal, _role = locked(db, deal_id, user_id)
    if deal.rail != "crypto" or not deal.address:
        raise BadRequest("no escrow address for this deal")
    if deal.state in ("accepted", "cancelled", "closed"):
        try:
            seen, sure = spends.deposited(deal, 0), spends.deposited(deal, spends.min_conf())
        except RuntimeError as exc:
            raise Conflict("the Bitcoin node cannot be reached right now; try again later") from exc
        deal.meta = {**(deal.meta or {}), "deposit": {"seen_minor": seen, "confirmed_minor": sure,
                                                      "checked_at": utcnow().isoformat()}}
        if deal.state == "accepted" and sure >= deal.total_minor:
            mark_funded(db, deal, "chain", sure)
    return deal


def funding_status(deal: EscrowDeal) -> dict:
    return {"deal_id": deal.id, "state": deal.state, "rail": deal.rail, "amount_minor": deal.total_minor,
            "currency": deal.currency, "address": deal.address, "kyc_required": compliance.kyc_required(deal),
            "web_only_checkout": compliance.get_config().web_only_checkout,
            "notice": "Agora never holds funds. Cards: payment on acceptance (the processor holds the money in the "
                      "seller's own account; not escrow). Crypto: a 2-of-3 wallet Agora cannot spend."}
