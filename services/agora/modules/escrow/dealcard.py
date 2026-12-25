"""The Deal Card: every term of a deal on one object, who may see it, and deals an AI agent drafts."""
from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Forbidden, NotFound

from . import compliance, fees, titlemove
from .arbiter import (  # noqa: F401 - re-exported: the named arbiter's steps live in arbiter.py
    ARBITER_OUTCOMES,
    arbiter_of,
    conflicts,
    decide,
    expertise_ok,
    new_tie,
    nominate_arbiter,
    outcome_to_bps,
    require_arbiter,
    respond_arbiter,
)
from .base import _expect, _parse_deadline, get_deal, locked, record, role_of
from .models import EscrowDeal

log = logging.getLogger("agora.escrow")

CARD_KEYS = ("deliverable", "check", "licence", "review_window_hours", "delivery_deadline", "grace_hours",
             "expertise", "banned_items_ack")
MAX_HOURS = 24 * 90
PAYMENT_LABELS = {
    "card": "Payment on acceptance: the payment processor holds the money in the seller's own connected account; "
            "Agora only controls when it is paid out. This is not escrow.",
    "crypto": "Three-key Bitcoin wallet: buyer, seller and the named arbiter each hold one key; any two move the "
              "money. Agora holds no key and cannot recover a lost key.",
}


# --- card terms ------------------------------------------------------------------------------------
def _hours(card: dict[str, Any], key: str, default: int, low: int, high: int) -> int:
    raw = card.get(key)
    try:
        hours = default if raw is None or (key == "review_window_hours" and raw == 0) else int(raw)
    except (TypeError, ValueError) as exc:
        raise BadRequest(f"{key} must be a number of hours") from exc
    if not low <= hours <= high:
        raise BadRequest(f"{key.replace('_', ' ')} must be between {low} and {high}")
    return hours


def normalize_card(card: dict[str, Any]) -> dict[str, Any]:
    unknown = set(card) - set(CARD_KEYS)
    if unknown:
        raise BadRequest(f"unknown deal card fields: {sorted(unknown)}")
    cfg = compliance.get_config()
    lic = card.get("licence") or {}
    if isinstance(lic, str):
        lic = {"terms": lic}
    check = card.get("check") or {"kind": "buyer_accepts"}
    if not isinstance(check, dict):
        check = {"kind": str(check)[:200]}
    if not isinstance(lic, dict) or len(json.dumps(check, default=str)) > 8_000:
        raise BadRequest("the licence or the check on this deal card is not usable")
    deadline = _parse_deadline(card.get("delivery_deadline"))
    ids = [str(i).strip()[:128] for i in (lic.get("ipregistry_record_ids") or []) if str(i).strip()][:20]
    share = titlemove.clean_share(lic.get("transfer_share_bps"), ids)
    return {
        "deliverable": str(card.get("deliverable") or "")[:2000],
        "check": check,
        "licence": {"terms": str(lic.get("terms") or "")[:4000],
                    "ipregistry_record_ids": ids, **({"transfer_share_bps": share} if share else {})},
        "review_window_hours": _hours(card, "review_window_hours", cfg.default_review_window_hours, 1, MAX_HOURS),
        "delivery_deadline": deadline.isoformat() if deadline else None,
        "grace_hours": _hours(card, "grace_hours", cfg.default_grace_hours, 0, MAX_HOURS),
        "expertise": [str(x)[:100] for x in (card.get("expertise") or [])][:10],
    }


def update_card(db: Session, deal_id: str, user_id: str, card: dict[str, Any]) -> EscrowDeal:
    """The card alone, in draft. After that `terms.revise` changes terms (it resets the signatures)."""
    from . import terms

    deal, _role = locked(db, deal_id, user_id)
    _expect(deal, "draft")  # terms are fixed once proposed; both sides sign exactly what they see
    terms.revise(db, deal_id, user_id, {"card": card})
    record(db, deal, user_id, "card_updated", None)
    return deal


class AgentNeedsHuman(Forbidden):
    """Refused, and passport queued an approval for the owner. The route must answer 403 WITHOUT rolling back,
    or the owner would never see the request (nothing else has been written at that point)."""

    def __init__(self, approval_id: str):
        super().__init__("this agent's spending allowance does not cover this deal; a human must approve")
        self.approval_id = approval_id


def _passport_agent_id(db: Session, agent_id: str) -> str:
    """Escrow knows the acting agent by its User id (the principal); passport's allowance is keyed by the agent id.
    passport.api.agent_id_for_user maps one to the other for bring-your-own AND built-in agents. Humans, unknown
    and ambiguous ids pass through unchanged, and passport denies them."""
    from agora.core.models import User

    user = db.get(User, agent_id)
    if user is None or not user.is_agent:
        return agent_id
    try:
        from agora.modules.passport import api as passport

        return passport.agent_id_for_user(db, agent_id) or agent_id
    except (ImportError, AttributeError):
        return agent_id


def authorize_agent(db: Session, agent_id: str, amount_minor: int, currency: str, purpose: str,
                    counterparty_id: str | None = None) -> None:
    """Agent-initiated deals must pass passport.api.authorize_spend; without that module a human must act."""
    try:
        from agora.modules.passport import api as passport

        fn = passport.authorize_spend
    except (ImportError, AttributeError) as exc:
        raise Forbidden("an AI agent cannot open a paid deal on its own; a human must approve") from exc
    res = fn(db, _passport_agent_id(db, agent_id), amount_minor, f"escrow:{purpose}:{currency}", counterparty_id)
    allowed = res.get("allowed") if isinstance(res, dict) else bool(res)
    if not allowed and isinstance(res, dict) and res.get("needs_human") and res.get("approval_id"):
        raise AgentNeedsHuman(str(res["approval_id"]))
    if not allowed:
        raise Forbidden("this agent's spending allowance does not cover this deal; a human must approve")


# --- the card object -------------------------------------------------------------------------------
def viewer_role(db: Session, deal: EscrowDeal, user_id: str) -> str:
    role = role_of(db, deal, user_id)
    if role:
        return role
    arb = arbiter_of(deal)
    if arb and arb.get("user_id") == user_id and arb.get("status") in ("nominated", "accepted"):
        return "arbiter"
    if user_id == (deal.meta or {}).get("initiated_by_agent"):
        return "agent"  # the AI agent that drafted it may read it, nothing else
    raise NotFound("deal not found")


def fee_note(deal: EscrowDeal) -> str:
    if fees.mode_of(deal) == fees.INVOICE:
        return "Agora's fee is invoiced separately from the deal money."
    if fees.mode_of(deal) == fees.APPLICATION:
        return ("The payment partner takes Agora's fee out of the payment when the buyer pays; what goes back to the "
                "buyer goes back in full.")
    return "Agora's fee is taken from what the seller receives."


def _persona(db: Session, user_id: str | None) -> dict | None:
    if not user_id:
        return None
    try:
        from agora.modules.profile import api as profile

        fn = getattr(profile, "persona_for", None)
        return fn(db, user_id) if fn else {"user_id": user_id}
    except Exception:  # noqa: BLE001 - the card still renders without a persona
        return {"user_id": user_id}


def _licence_records(db: Session, ids: list[str], viewer_id: str) -> list[dict]:
    out = []
    try:
        from agora.modules.ipregistry import api as ipregistry
    except ImportError:
        return [{"record_id": i, "found": None} for i in ids]
    for rid in ids:
        rec = ipregistry.get_record(db, rid, viewer_id)
        out.append({"record_id": rid, "found": rec is not None,
                    "title": (rec or {}).get("title"), "license": (rec or {}).get("license"),
                    "sha256": (rec or {}).get("sha256")})
    return out


def build_card(db: Session, deal_id: str, viewer_id: str) -> dict[str, Any]:
    from . import api
    deal = get_deal(db, deal_id)
    role = viewer_role(db, deal, viewer_id)
    status = api.deal_status(db, deal_id)
    card = (deal.meta or {}).get("card") or normalize_card({})
    arb = arbiter_of(deal)
    return {
        "deal_id": deal.id, "state": deal.state, "your_role": role, "title": deal.title,
        "description": deal.description, "purpose": deal.purpose,
        "parties": {"buyer": _persona(db, deal.buyer_id), "buyer_group_id": deal.buyer_group_id,
                    "seller": _persona(db, deal.seller_id),
                    "signed": {"buyer": deal.buyer_signed_at is not None, "seller": deal.seller_signed_at is not None}},
        "deliverable": card.get("deliverable"), "check": card.get("check"),
        "price": {"total_minor": deal.total_minor, "currency": deal.currency, "fee_bps": deal.fee_bps,
                  "fee_note": fee_note(deal)},
        "milestones": status["milestones"],
        "licence": {**card.get("licence", {}),
                    "records": _licence_records(db, card.get("licence", {}).get("ipregistry_record_ids", []),
                                                viewer_id),
                    "note": "Licence terms travel with the item's fingerprint. Agora records claims; it does not "
                            "decide who owns anything."},
        "arbiter": ({"user_id": arb["user_id"], "status": arb["status"], "persona": _persona(db, arb["user_id"]),
                     "powers": sorted(ARBITER_OUTCOMES)} if arb else None),
        "disputes_fallback": None if arb else "governance dispute ladder (mediation, then arbitration)",
        "release_rules": {
            "two_signatures": "buyer approval of a delivered milestone (seller delivered = seller's signature)",
            "passed_check": "automatic checks (hash_match, seal_unsealed, referee_check, score_threshold) release "
                            "on pass",
            "review_window_hours": card.get("review_window_hours"),
            "delivery_deadline": card.get("delivery_deadline"), "grace_hours": card.get("grace_hours"),
            "timeouts": "buyer silent through the review window -> paid to seller; seller misses the deadline "
                        "plus grace -> refunded to buyer",
        },
        "payment": {"rail": deal.rail, "label": PAYMENT_LABELS.get(deal.rail, ""),
                    "key_mode": (deal.meta or {}).get("key_mode"), "address": deal.address},
        "initiated_by_agent": (deal.meta or {}).get("initiated_by_agent"),
        "notices": ["Agora never holds or controls deal money.", "Not legal, tax or financial advice.",
                    ("Banned: personal data without a legal basis, human-subject data without ethics approval, "
                    "export-controlled items, hazardous know-how.")],
    }
