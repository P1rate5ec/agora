"""What the two sides see of a purchase: the agreed terms, where the money and the file are, and what comes next."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import NotFound
from agora.core.release_gate import FeatureUnavailable

from . import held
from .claims import with_text
from .models import LtpPurchase


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _money(db: Session, p: LtpPurchase) -> str:
    """none | waiting (to be paid) | held (at the processor) | sending | paid_out | refunded | disputed | stopped"""
    from .service import deal_view

    if not p.deal_id:
        return "none"
    try:
        deal, ms = deal_view(db, p)
    except NotFound:
        return "none"
    except FeatureUnavailable:  # deals are switched off: an export still says everything else
        return "unknown"
    if deal in ("disputed", "cancelled"):
        return {"disputed": "disputed", "cancelled": "stopped"}[deal]
    return {"released": "paid_out", "releasing": "sending", "refunded": "refunded", "split": "paid_out",
            "payout_failed": "sending"}.get(ms, "held" if deal in ("funded", "in_progress") else "waiting")


def _step(p: LtpPurchase, role: str, money: str) -> dict[str, Any]:
    """Whose turn it is and what the viewer can do now. Codes, so each app words them itself."""
    if p.state == "awaiting_deposit":
        return {"turn": "seller", "next": "hand_over" if role == "seller" else "wait_for_file"}
    if p.state == "deposited":
        if money == "held":
            return {"turn": "both", "next": "check"}
        if money == "disputed":
            return {"turn": "arbiter", "next": "wait_for_decision"}
        return {"turn": "buyer", "next": "pay" if role == "buyer" else "wait_for_payment"}
    if p.state == "exchange_failed":
        return {"turn": "both", "next": "retry"}
    if p.state == "exchanged":
        gone = p.wiped_at is not None
        return {"turn": "none", "next": "download" if role == "buyer" and not gone else "done"}
    return {"turn": "none", "next": "done"}


def to_dict(db: Session, p: LtpPurchase, viewer_id: str | None = None) -> dict:
    from .service import OPEN, terms

    t, money = terms(db, p), _money(db, p)
    role = "seller" if viewer_id == p.seller_id else "buyer"
    out = {"id": p.id, "listing_id": p.listing_id, "buyer_id": p.buyer_id, "seller_id": p.seller_id,
           "state": p.state, "deal_id": p.deal_id, "key_seal_id": p.key_seal_id, "arbiter_id": p.arbiter_id,
           "ground_session_id": p.ground_session_id, "results": p.results or {}, "error": p.error,
           "title": t["title"], "descriptor": t["descriptor"], "assertions": with_text(t["assertions"]),
           "artifact_sha256": t["artifact_sha256"], "price_minor": t["price_minor"], "currency": t["currency"],
           "money": money, **_step(p, role, money), "can_stop": p.state in OPEN and money != "disputed",
           "package": {"sha256": p.package_sha256, "size": p.package_size,
                       "available": p.wiped_at is None and p.package_sha256 is not None},
           "history": p.history or [], "expires_at": _iso(p.expires_at), "created_at": _iso(p.created_at)}
    if viewer_id is not None:
        out["role"] = role
        if role == "seller" and p.state == "awaiting_deposit":
            out["upload"] = {"key_received": p.key_seal_id is not None, "received": held.received(p.ground_session_id),
                             "max_bytes": held.max_artifact_bytes()}
    return out
