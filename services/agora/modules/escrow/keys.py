"""Crypto rail: the three PUBLIC keys of a deal, payout addresses and the 2-of-3 address. Re-exported by service.py."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest

from . import bitcoin
from .base import _expect, get_deal, record, require_role
from .models import EscrowDeal


def set_pubkey(db: Session, deal_id: str, user_id: str, pubkey: str, payout_address: str | None = None) -> EscrowDeal:
    """Buyer and seller each register their own PUBLIC key (from their own wallet), and optionally the address
    their share is paid to (refund address for the buyer, payout address for the seller). Fixed once funded."""
    deal = get_deal(db, deal_id)
    role = require_role(db, deal, user_id)
    if deal.rail != "crypto":
        raise BadRequest("not a crypto deal")
    _expect(deal, "draft", "proposed", "accepted")
    try:
        key = bitcoin.validate_pubkey(pubkey).hex()
    except bitcoin.InvalidKey as exc:
        raise BadRequest(str(exc)) from exc
    if key in {deal.buyer_pubkey, deal.seller_pubkey, third_pubkey(deal)} - {getattr(deal, f"{role}_pubkey"), None}:
        raise BadRequest("each party must use a distinct key")
    if payout_address:
        from .psbt import SpendError, address_script

        try:
            address_script(payout_address, deal.network or "regtest")
        except (SpendError, ImportError, KeyError) as exc:
            raise BadRequest(f"payout address: {exc}") from exc
        meta = dict(deal.meta or {})
        meta["payout_addresses"] = {**(meta.get("payout_addresses") or {}), role: payout_address.strip()}
        deal.meta = meta
    setattr(deal, f"{role}_pubkey", key)
    refresh_address(deal)
    record(db, deal, user_id, "pubkey_set", None, role=role)
    return deal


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
