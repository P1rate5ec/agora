"""Create a draft deal: every term is checked here, before anyone sees or signs it. Re-exported by service.py."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Forbidden
from agora.core.ids import new_id

from . import bitcoin, compliance
from .base import CONDITIONS, HEX64, PURPOSES, _blocked, _is_group_admin, _parse_deadline, record
from .models import EscrowDeal, EscrowMilestone


def _node_network() -> str | None:
    """The network of the configured Bitcoin node (AGORA_ESCROW_BTC_NETWORK) when the real chain provider is on:
    crypto deals default to it and may not use another one. None with the fake chain (dev/tests: regtest)."""
    from agora.core.config import get_settings

    s = get_settings()
    return s.escrow_btc_network if s.escrow_chain_provider.strip().lower() == "bitcoin_core" else None


def create_deal(db: Session, created_by: str, seller_id: str, title: str, milestones_in: list[dict],
                buyer_id: str | None = None, buyer_group_id: str | None = None, description: str = "",
                purpose: str = "other", currency: str = "USD", rail: str = "card",
                fee_bps: int | None = None, network: str | None = None, card: dict | None = None,
                arbiter_id: str | None = None, agent_id: str | None = None) -> EscrowDeal:
    """`card`: Deal Card terms (see dealcard.normalize_card). `arbiter_id`: named arbiter (must accept before
    funding). `agent_id`: set when an AI agent initiates the deal; it must pass passport.api.authorize_spend."""
    cfg = compliance.get_config()
    if purpose not in PURPOSES:
        raise BadRequest(f"purpose must be one of {PURPOSES}")
    if rail not in ("card", "crypto"):
        raise BadRequest("rail must be card or crypto")
    currency = currency.upper()
    if currency not in cfg.currencies or (rail == "crypto") != (currency == "BTC"):
        raise BadRequest("unsupported currency for this rail (crypto deals are in BTC satoshis)")
    if buyer_group_id:
        if not _is_group_admin(db, buyer_group_id, created_by):
            raise Forbidden("only a group admin can create a group-funded deal")
        buyer_id = created_by
    buyer_id = buyer_id or created_by
    if created_by not in (buyer_id, seller_id):
        raise Forbidden("you must be the buyer or the seller")
    if buyer_id == seller_id:
        raise BadRequest("buyer and seller must differ")
    if _blocked(db, buyer_id, seller_id):
        raise Forbidden("you cannot make a deal with this person")
    if not milestones_in:
        raise BadRequest("at least one milestone is required")
    fee = cfg.fee_bps if fee_bps is None else int(fee_bps)
    if not 0 <= fee <= 10_000:
        raise BadRequest("fee_bps must be within 0..10000")
    total = 0
    for m in milestones_in:
        amt = int(m.get("amount_minor", 0))
        if amt <= 0:
            raise BadRequest("milestone amounts must be positive integers (minor units)")
        if m.get("condition", "both_sign_off") not in CONDITIONS:
            raise BadRequest(f"condition must be one of {CONDITIONS}")
        if m.get("condition") == "hash_match" and not HEX64.match(str(m.get("params", {}).get("sha256", ""))):
            raise BadRequest("hash_match needs params.sha256 (64 lowercase hex chars)")
        if m.get("condition") == "seal_unsealed" and not m.get("params", {}).get("seal_id"):
            raise BadRequest("seal_unsealed needs params.seal_id")
        if m.get("condition") == "deadline" and not m.get("deadline"):
            raise BadRequest("deadline condition needs a deadline")
        if m.get("condition") == "referee_check" and not m.get("params", {}).get("check"):
            raise BadRequest("referee_check needs params.check (the agreed check spec)")
        if m.get("condition") == "score_threshold" and not isinstance(m.get("params", {}).get("threshold"),
                                                                       (int, float)):
            raise BadRequest("score_threshold needs a numeric params.threshold")
        total += amt
    deal = EscrowDeal(id=new_id("deal"), created_by=created_by, buyer_id=buyer_id, buyer_group_id=buyer_group_id,
                      seller_id=seller_id, title=title[:200], description=description, purpose=purpose,
                      rail=rail, currency=currency, total_minor=total, fee_bps=fee, state="draft")
    from . import dealcard

    meta: dict[str, Any] = {"card": dealcard.normalize_card(card or {})}
    if agent_id:
        dealcard.authorize_agent(db, agent_id, total, currency, purpose, seller_id if agent_id != seller_id else buyer_id)
        meta["initiated_by_agent"] = agent_id
    if rail == "crypto":
        deal.network = network or _node_network() or cfg.default_network
        if deal.network not in cfg.networks:
            raise BadRequest("unknown network")
        if _node_network() and deal.network != _node_network():
            raise BadRequest(f"this server's Bitcoin node runs on {_node_network()}")
        if cfg.legacy_agora_key and not arbiter_id:
            meta["key_mode"] = "legacy_agora"  # LEGACY (off by default): Agora's KMS key is the third key
            deal.agora_key_ref, deal.agora_pubkey = cfg.agora_key_ref, bitcoin.validate_pubkey(cfg.agora_pubkey).hex()
        else:
            meta["key_mode"] = "arbiter"  # buyer, seller, named arbiter; Agora holds no key
    deal.meta = meta
    compliance.check_limits(db, deal)
    db.add(deal)
    db.flush()
    for i, m in enumerate(milestones_in):
        db.add(EscrowMilestone(deal_id=deal.id, position=i, amount_minor=int(m["amount_minor"]),
                               description=str(m.get("description", "")),
                               condition=m.get("condition", "both_sign_off"),
                               condition_params=dict(m.get("params", {})),
                               deadline=_parse_deadline(m.get("deadline"))))
    record(db, deal, created_by, "created", "draft")
    if arbiter_id:
        dealcard.nominate_arbiter(db, deal.id, created_by, arbiter_id)
    return deal
