"""Create a draft deal: every term is checked here, before anyone sees or signs it. Re-exported by service.py."""
from __future__ import annotations

import json
import math
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Forbidden
from agora.core.ids import new_id
from agora.fieldlimits import TEXT

from . import agentspend, bitcoin, compliance, titlemove
from .base import (
    CONDITIONS,
    HEX64,
    PURPOSES,
    _blocked,
    _is_group_admin,
    _notify,
    _parse_deadline,
    person_ok,
    record,
)
from .models import EscrowDeal, EscrowMilestone


def _node_network() -> str | None:
    """The network of the configured Bitcoin node (AGORA_ESCROW_BTC_NETWORK) when the real chain provider is on:
    crypto deals default to it and may not use another one. None with the fake chain (dev/tests: regtest)."""
    from agora.core.config import get_settings

    s = get_settings()
    return s.escrow_btc_network if s.escrow_chain_provider.strip().lower() == "bitcoin_core" else None


def _owner_of_agent(db: Session, agent_id: str | None) -> str | None:
    from agora.core.models import User

    who = db.get(User, agent_id) if agent_id else None
    return who.owner_user_id if who is not None and who.is_agent else None


MAX_MILESTONES = 50
MAX_PARAMS = 8_000  # characters of JSON in one milestone's check


def clean_milestones(milestones_in: list[dict]) -> list[dict[str, Any]]:
    """Every step of a deal, checked: amounts are whole minor units and each condition has what it needs."""
    if not milestones_in:
        raise BadRequest("at least one milestone is required")
    if len(milestones_in) > MAX_MILESTONES:
        raise BadRequest(f"a deal can have at most {MAX_MILESTONES} milestones")
    out = []
    for m in milestones_in:
        raw, params = m.get("amount_minor", 0), m.get("params") or {}
        if isinstance(raw, bool) or not isinstance(raw, int | str | float) or int(raw) != float(raw) or int(raw) <= 0:
            raise BadRequest("milestone amounts must be positive integers (minor units)")
        cond = m.get("condition") or "both_sign_off"
        if cond not in CONDITIONS:
            raise BadRequest(f"condition must be one of {CONDITIONS}")
        if not isinstance(params, dict) or len(json.dumps(params, default=str)) > MAX_PARAMS:
            raise BadRequest("the check of a milestone is too large")
        if cond == "hash_match" and not HEX64.match(str(params.get("sha256", ""))):
            raise BadRequest("hash_match needs params.sha256 (64 lowercase hex chars)")
        if cond == "seal_unsealed" and not params.get("seal_id"):
            raise BadRequest("seal_unsealed needs params.seal_id")
        if cond == "deadline" and not m.get("deadline"):
            raise BadRequest("deadline condition needs a deadline")
        if cond == "referee_check" and not params.get("check"):
            raise BadRequest("referee_check needs params.check (the agreed check spec)")
        limit = params.get("threshold")
        if cond == "score_threshold" and (isinstance(limit, bool) or not isinstance(limit, int | float)
                                          or not math.isfinite(limit)):
            raise BadRequest("score_threshold needs a numeric params.threshold")
        out.append({"amount_minor": int(raw), "description": str(m.get("description") or "")[:TEXT], "condition": cond,
                    "params": dict(params), "deadline": _parse_deadline(m.get("deadline"))})
    return out


def _refuse_scam_words(*texts: str) -> None:
    """The other party reads these words before they pay. Contact details are normal in an agreement and stay allowed."""
    from agora.modules.moderation.api import check_text, plain_reasons

    for text in texts:
        why = [r for r in check_text(text or "")[1] if r.startswith(("wordlist:", "classifier:"))]
        if why:
            raise BadRequest("text not allowed: " + plain_reasons(why))


def add_milestones(db: Session, deal: EscrowDeal, clean: list[dict[str, Any]]) -> None:
    for i, m in enumerate(clean):
        db.add(EscrowMilestone(deal_id=deal.id, position=i, amount_minor=m["amount_minor"],
                               description=m["description"], condition=m["condition"], condition_params=m["params"],
                               deadline=m["deadline"]))
    db.flush()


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
    owner = _owner_of_agent(db, agent_id)
    if owner:  # an AI agent only drafts: the person behind it is the party who proposes, signs and pays
        buyer_id, seller_id = (owner if buyer_id == agent_id else buyer_id), (owner if seller_id == agent_id else seller_id)
    if buyer_group_id and rail == "crypto":
        raise BadRequest("a group pays from its group wallet; choose the card rail for a group deal")
    if buyer_id == seller_id:
        raise BadRequest("buyer and seller must differ")
    if _blocked(db, buyer_id, seller_id):
        raise Forbidden("you cannot make a deal with this person")
    for who in {buyer_id, seller_id} - ({agent_id} if agent_id else set()):
        if not person_ok(db, who):  # one answer for every reason: unknown, left, banned, an AI agent or under age
            raise BadRequest("the other person cannot take part in paid deals")
    fee = cfg.fee_bps if fee_bps is None else int(fee_bps)
    if not 0 <= fee <= 10_000:
        raise BadRequest("fee_bps must be within 0..10000")
    clean = clean_milestones(milestones_in)
    _refuse_scam_words(title, description, *(m["description"] for m in clean))
    total = sum(m["amount_minor"] for m in clean)
    deal = EscrowDeal(id=new_id("deal"), created_by=created_by, buyer_id=buyer_id, buyer_group_id=buyer_group_id,
                      seller_id=seller_id, title=title.strip()[:200], description=description[:TEXT], purpose=purpose,
                      rail=rail, currency=currency, total_minor=total, fee_bps=fee, state="draft")
    from . import dealcard

    meta: dict[str, Any] = {"card": dealcard.normalize_card(card or {})}
    if agent_id:
        spend = agentspend.authorize(db, agent_id, total, currency, purpose,
                                     seller_id if agent_id != seller_id else buyer_id)
        meta["initiated_by_agent"] = agent_id
        if spend:
            meta["agent_spend"] = {"id": spend}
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
    titlemove.require_possible(deal)
    compliance.check_limits(db, deal)
    db.add(deal)
    db.flush()
    add_milestones(db, deal, clean)
    record(db, deal, created_by, "created", "draft")
    if arbiter_id:
        dealcard.nominate_arbiter(db, deal.id, created_by, arbiter_id)
    if owner:
        _notify(db, owner, "escrow_agent_draft", "Your AI agent drafted a deal for you", deal)
    return deal
