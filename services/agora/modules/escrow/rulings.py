"""Rulings of the governance ladder that escrow could not apply at once.

Governance announces a ruling as an event, once. The money may not be movable at that moment (an operator pause, the
buyer's bank reviewing the payment, escrow itself switched off), and a missed announcement would leave the deal in
dispute for ever. So a ruling that cannot be applied is written down on the deal, and every escrow tick applies what
waits and asks governance about disputes it never answered for.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .base import already_done, record
from .disputes import apply_resolution, note_unsplit_resolution, parse_resolution
from .models import EscrowDeal, EscrowDispute, EscrowEvent

log = logging.getLogger("agora.escrow")
WAITING = "resolution_waiting"


def on_ruling(db: Session, dispute_id: str, payload: dict[str, Any]) -> None:
    deal = db.scalar(select(EscrowDeal).where(EscrowDeal.dispute_id == dispute_id))
    if deal is None or deal.state != "disputed":
        return
    split = parse_resolution(payload.get("resolution"))
    if split is None or payload.get("resolved") is False:
        if not _noted(db, deal, "resolution_needs_split"):
            note_unsplit_resolution(db, dispute_id, payload)
        return
    try:
        with db.begin_nested():
            apply_resolution(db, dispute_id, split, actor=None)
    except Exception as exc:  # noqa: BLE001 - paused, contested or a partner error: kept, and tried again by `follow`
        log.warning("the ruling on deal %s waits: %s", deal.id, type(exc).__name__)
        key = f"{WAITING}:{dispute_id}"[:128]
        if not already_done(db, deal.id, key):
            record(db, deal, None, WAITING, None, idem_key=key, dispute_id=dispute_id, **split)


def _noted(db: Session, deal: EscrowDeal, action: str) -> EscrowEvent | None:
    rows = db.scalars(select(EscrowEvent).where(EscrowEvent.deal_id == deal.id, EscrowEvent.action == action))
    return next((e for e in rows if (e.data or {}).get("dispute_id") == deal.dispute_id), None)


def follow(db: Session) -> list[dict[str, Any]]:
    """Job: apply rulings that wait, and pick up the ones whose announcement was missed."""
    out: list[dict[str, Any]] = []
    for deal in db.scalars(select(EscrowDeal).where(EscrowDeal.state == "disputed").order_by(EscrowDeal.id)).all():
        if not deal.dispute_id or db.get(EscrowDispute, deal.dispute_id) is not None:
            continue  # decided inside escrow
        waiting = _noted(db, deal, WAITING)
        ruling = {"resolution": waiting.data} if waiting is not None else _ask(db, deal)
        if ruling is None:
            continue
        on_ruling(db, deal.dispute_id, ruling)
        if already_done(db, deal.id, f"resolution:{deal.dispute_id}"):
            out.append({"deal_id": deal.id, "milestone_id": None, "action": "ruling_applied"})
    return out


def _ask(db: Session, deal: EscrowDeal) -> dict[str, Any] | None:
    from .settlement import _governance

    try:
        with db.begin_nested():
            st = _governance().dispute_status(db, deal.dispute_id)
    except Exception:  # noqa: BLE001 - governance is off, or does not know this case
        return None
    if not isinstance(st, dict) or st.get("status") not in ("resolved", "unresolved"):
        return None
    return {"resolution": st.get("resolution"), "resolved": st["status"] == "resolved", "outcome": st.get("outcome")}
