"""Crypto rail: the three PUBLIC keys of a deal, payout addresses and the 2-of-3 address. Re-exported by service.py."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict

from . import bitcoin
from .addresses import InvalidAddress, output_script
from .base import _expect, locked, record
from .compliance import get_config
from .models import EscrowDeal
from .providers import get_psbt_coordinator


def set_pubkey(db: Session, deal_id: str, user_id: str, pubkey: str, payout_address: str | None = None) -> EscrowDeal:
    """Buyer and seller each register their own PUBLIC key (from their own wallet), and the address their share is
    paid to (refund address for the buyer, payout address for the seller). Fixed once the deposit address was handed
    to the buyer: another key would be another address, and coins sent to the old one would be out of reach here."""
    deal, role = locked(db, deal_id, user_id)
    if deal.rail != "crypto":
        raise BadRequest("not a crypto deal")
    _expect(deal, "draft", "proposed", "accepted")
    try:
        key = bitcoin.validate_pubkey(pubkey).hex()
    except bitcoin.InvalidKey as exc:
        raise BadRequest(str(exc)) from exc
    if (deal.meta or {}).get("deposit_address") and key != getattr(deal, f"{role}_pubkey"):
        raise Conflict("the deposit address is already in use, so the keys are fixed")
    others = {deal.buyer_pubkey if role == "seller" else deal.seller_pubkey, third_pubkey(deal)}
    if key in others:
        raise BadRequest("each party must use a distinct key")
    if payout_address:
        _set_address(deal, role, payout_address)
    setattr(deal, f"{role}_pubkey", key)
    refresh_address(deal)
    record(db, deal, user_id, "pubkey_set", None, role=role)
    return deal


def _set_address(deal: EscrowDeal, role: str, payout_address: str) -> None:
    try:
        script = output_script(payout_address, deal.network or "regtest")
        used = {r: output_script(a, deal.network or "regtest")
                for r, a in ((deal.meta or {}).get("payout_addresses") or {}).items() if r != role}
    except InvalidAddress as exc:
        raise BadRequest(f"payout address: {exc}") from exc
    if script in used.values():
        raise BadRequest("payout address: the other side already uses this address; check that you copied your own")
    if deal.address and script == output_script(deal.address, deal.network or "regtest"):
        raise BadRequest("payout address: this is the deal's own address; use one from your wallet")
    meta = dict(deal.meta or {})
    meta["payout_addresses"] = {**(meta.get("payout_addresses") or {}), role: payout_address.strip()}
    deal.meta = meta


def set_payout_address(db: Session, deal_id: str, user_id: str, payout_address: str) -> EscrowDeal:
    """The address alone, at any time while nothing waits to be signed: a lost wallet must not strand the money."""
    from .models import EscrowSpend

    deal, role = locked(db, deal_id, user_id)
    if deal.rail != "crypto":
        raise BadRequest("not a crypto deal")
    if db.scalar(select(EscrowSpend.id).where(EscrowSpend.deal_id == deal.id, EscrowSpend.status == "pending").limit(1)):
        raise Conflict("a payment of this deal is waiting for signatures; finish it first")
    _set_address(deal, role, payout_address)
    record(db, deal, user_id, "payout_address_set", None, role=role)
    return deal


def require_payout_addresses(deal: EscrowDeal) -> None:
    """Without them no payment out of the 2-of-3 address could ever be built. Not needed with the in-memory fake."""
    if not getattr(get_psbt_coordinator(), "needs_wallet_signatures", False):
        return
    have = (deal.meta or {}).get("payout_addresses") or {}
    for role, what in (("buyer", "the buyer's refund address"), ("seller", "the seller's payout address")):
        if not have.get(role):
            raise Conflict(f"{what} is missing; it is needed before money goes in")
    if deal.fee_bps and not get_config().btc_fee_address:
        raise Conflict("Bitcoin deals are not set up completely on this server yet")


def key_mode(deal: EscrowDeal) -> str:
    return (deal.meta or {}).get("key_mode", "legacy_agora" if deal.agora_pubkey else "arbiter")


def third_pubkey(deal: EscrowDeal) -> str | None:
    """The third multisig key: the named arbiter's (default) or Agora's (LEGACY mode only)."""
    if key_mode(deal) == "legacy_agora":
        return deal.agora_pubkey
    arb = (deal.meta or {}).get("arbiter") or {}
    return arb.get("pubkey") if arb.get("status") == "accepted" else None


def refresh_address(deal: EscrowDeal) -> None:
    third = third_pubkey(deal)
    if deal.rail == "crypto" and deal.buyer_pubkey and deal.seller_pubkey and third:
        out = bitcoin.escrow_output([deal.buyer_pubkey, deal.seller_pubkey, third], deal.network or "regtest")
        deal.witness_script, deal.address, deal.descriptor = out["witness_script"], out["address"], out["descriptor"]
