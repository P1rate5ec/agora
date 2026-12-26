"""Payment on acceptance. Agora never holds funds: paid answers become an escrow deal (sandbox rail only)."""
from __future__ import annotations

import logging
import os
from typing import Any

from sqlalchemy.orm import Session

from agora.core import release

from .models import Escalation

log = logging.getLogger("agora.secondopinion")
PAID_FLAG = "AGORA_FLAG_SECONDOPINION_PAID"


def paid_enabled() -> bool:
    """Paid answers need BOTH their own flag and a running escrow (which is off until payments are activated)."""
    return os.environ.get(PAID_FLAG, "0") == "1" and release.is_running("escrow")


def _passport():
    try:
        from agora.modules.passport import api as passport  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001
        return None
    return passport


def authorize_agent_spend(db: Session, esc: Escalation) -> bool:
    """True only if the agent's passport allowance covers the price. Missing module or any error -> False (human approves).

    On success the reservation id is kept on the escalation so it can be given back (`release_reservation`)."""
    if not esc.agent_id:
        return False
    passport = _passport()
    if passport is None:
        return False
    fn = getattr(passport, "authorize_spend", None)
    if fn is None:
        return False
    # esc.agent_id is the agent's own User id; passport keys allowances by the agent id (same mapping as escrow).
    mapper = getattr(passport, "agent_id_for_user", None)
    try:
        agent_id = (mapper(db, esc.agent_id) if mapper else None) or esc.agent_id
        res = fn(db, agent_id, esc.price_minor, "secondopinion", esc.claimed_by, currency=esc.currency)
    except Exception:
        log.exception("passport.authorize_spend failed")
        return False
    if isinstance(res, dict):
        ok = bool(res.get("allowed") or res.get("authorized") or res.get("ok"))
        if ok and res.get("spend_id"):
            esc.spend_id = str(res["spend_id"])[:64]
        return ok
    return bool(res)


def release_reservation(db: Session, esc: Escalation, why: str) -> bool:
    """Give an agent's reserved spend back to its allowance windows when the answer will not be paid for (cancelled,
    expired, no-show, rejected, refunded). Idempotent: the id is cleared, and passport ignores a second release.
    True when a reservation was actually given back."""
    spend_id = esc.spend_id
    if not spend_id:
        return False
    esc.spend_id = None
    passport = _passport()
    fn = getattr(passport, "release_spend", None) if passport is not None else None
    if fn is None:
        log.warning("passport.release_spend unavailable: the reservation stays until passport can release it")
        return False
    try:
        out = bool(fn(db, spend_id))
    except Exception:
        log.exception("passport.release_spend failed")
        return False
    if out:
        log.info("secondopinion: spend reservation released (%s)", why)
    return out


def create_deal(db: Session, esc: Escalation) -> str | None:
    """Draft escrow deal: requester buys, expert sells, one both_sign_off milestone. Returns the deal id or None."""
    try:
        from agora.modules.escrow import api as escrow
    except Exception:  # noqa: BLE001
        return None
    deal = escrow.create_deal(
        db, created_by=esc.requester_id, seller_id=esc.claimed_by or "", buyer_id=esc.requester_id,
        title=f"Second Opinion answer {esc.id[:8]}",
        milestones=[{"amount_minor": esc.price_minor, "description": "Expert answer, released when the requester accepts it",
                     "condition": "both_sign_off", "params": {}}],
        description="Paid on acceptance. Agora does not hold the funds.", purpose="other", currency=esc.currency, rail="card",
        **_card_kw(escrow, esc),
    )
    return deal["id"]


def deal_info(db: Session, deal_id: str | None) -> dict[str, Any] | None:
    if not deal_id:
        return None
    try:
        from agora.modules.escrow import api as escrow

        d = escrow.deal_status(db, deal_id)
    except Exception:  # noqa: BLE001
        return {"deal_id": deal_id, "state": "unknown"}
    mid = d["milestones"][0]["id"] if d.get("milestones") else None
    return {"deal_id": deal_id, "state": d["state"], "milestone_id": mid, "total_minor": d["total_minor"],
            "currency": d["currency"]}


def is_funded(db: Session, deal_id: str | None) -> bool:
    info = deal_info(db, deal_id)
    return bool(info and info["state"] in ("funded", "in_progress", "released", "closed", "disputed"))


def release_steps(db: Session, esc: Escalation) -> dict[str, Any]:
    """What the clients must call on escrow to release (escrow.api has no release function yet)."""
    info = deal_info(db, esc.deal_id) or {}
    mid = info.get("milestone_id")
    return {"deal": info, "release": f"/v1/escrow/deals/{esc.deal_id}/milestones/{mid}/approve",
            "dispute": f"/v1/escrow/deals/{esc.deal_id}/dispute"}


def _card_kw(escrow: Any, esc: Escalation) -> dict[str, Any]:
    """Deal Card terms, only if this escrow version accepts them."""
    import inspect

    if "card" not in inspect.signature(escrow.create_deal).parameters:
        return {}
    return {"card": {"deliverable": "A written expert answer to a Second Opinion question",
                     "check": "The requester accepts the answer (silence for the review window counts as acceptance)",
                     "review_window_hours": 72, "expertise": "verified by publication record"}}


def _milestone(db: Session, esc: Escalation) -> str | None:
    info = deal_info(db, esc.deal_id) or {}
    return info.get("milestone_id")


def deliver_if_funded(db: Session, esc: Escalation) -> bool:
    """Mark the answer as delivered on the deal (starts escrow's own review window). No-op unless funded."""
    if not esc.deal_id or not esc.claimed_by or not is_funded(db, esc.deal_id):
        return False
    try:
        from agora.modules.escrow import api as escrow

        escrow.deliver(db, esc.deal_id, _milestone(db, esc), esc.claimed_by, note="Second Opinion answer submitted")
        return True
    except Exception:
        log.exception("escrow deliver failed")
        return False


def try_release(db: Session, esc: Escalation) -> bool:
    """On acceptance: deliver (if not yet) and approve the milestone as the buyer. False -> client finishes in escrow."""
    if not is_funded(db, esc.deal_id):
        return False
    try:
        from agora.modules.escrow import api as escrow

        if not hasattr(escrow, "approve_release"):
            return False
        deliver_if_funded(db, esc)
        escrow.approve_release(db, esc.deal_id, _milestone(db, esc), esc.requester_id)
        return True
    except Exception:
        log.exception("escrow release failed")
        return False
