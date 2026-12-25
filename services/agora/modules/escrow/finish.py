"""Shared by releases, time-outs and disputes: build a crypto spend, and close the deal when all is settled."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from agora.core.errors import Conflict

from .base import milestones, record
from .models import EscrowDeal
from .providers import build_spend

log = logging.getLogger("agora.escrow")
SETTLED = ("released", "refunded", "split")


def _build(deal: EscrowDeal, outputs: dict[str, int]) -> str:
    try:
        return build_spend(deal, outputs)
    except ValueError as exc:  # psbt.SpendError: no payout address, not enough confirmed funds, ...
        raise Conflict(f"cannot prepare the crypto spend: {exc}") from exc


def _transfer_titles(db: Session, deal: EscrowDeal) -> None:
    """Final release: tell ipregistry the licensed records moved seller -> buyer. Never blocks the money state."""
    import os

    try:
        if os.environ.get("AGORA_FLAG_IP_TITLES", "0") != "1":
            return
        lic = ((deal.meta or {}).get("card") or {}).get("licence") or {}
        ids = lic.get("ipregistry_record_ids") or []
        if not ids or not lic.get("terms"):
            return
        from agora.modules.ipregistry import api as ipregistry
    except Exception:  # noqa: BLE001 - module missing or malformed card: skip silently
        return
    for rid in ids:
        try:
            with db.begin_nested():
                terms = ipregistry.active_terms(db, rid)
                ipregistry.record_transfer(db, rid, deal.seller_id, deal.buyer_id, deal.id,
                                           (terms or {}).get("id"))
        except Exception:  # noqa: BLE001 - registry trouble must not touch the money transition
            log.warning("ipregistry transfer skipped for deal %s", deal.id)


def _maybe_finish(db: Session, deal: EscrowDeal, actor: str | None) -> None:
    ms_all = milestones(db, deal.id)
    if not all(m.state in SETTLED for m in ms_all):
        return
    if deal.state == "in_progress" and all(m.state == "released" for m in ms_all):
        deal.outcome = "released"
        record(db, deal, actor, "released", "released")
        _transfer_titles(db, deal)
    if deal.state in ("funded", "in_progress"):  # time-outs refunded some or all milestones
        deal.outcome = "refunded" if all(m.state == "refunded" for m in ms_all) else "mixed"
        record(db, deal, actor, "settled", "released" if deal.outcome == "mixed" else "refunded")
        record(db, deal, actor, "closed", "closed", outcome=deal.outcome)
        return
    if deal.state in ("released", "disputed", "settling"):  # settling: a returned payout was paid again (C4)
        deal.outcome = deal.outcome or "resolved"
        record(db, deal, actor, "closed", "closed", outcome=deal.outcome)
