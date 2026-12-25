"""Shared by releases, time-outs and disputes: what is settled, and closing the deal when all of it is."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import titlemove
from .base import milestones, record, tell
from .models import EscrowDeal

SETTLED = ("released", "refunded", "split")


def _maybe_finish(db: Session, deal: EscrowDeal, actor: str | None) -> None:
    ms_all = milestones(db, deal.id)
    if not all(m.state in SETTLED for m in ms_all):
        return
    if deal.state == "in_progress" and all(m.state == "released" for m in ms_all):
        deal.outcome = "released"
        record(db, deal, actor, "released", "released")
        titlemove.on_paid(db, deal)
    if deal.state in ("funded", "in_progress"):  # time-outs refunded some or all milestones
        deal.outcome = "refunded" if all(m.state == "refunded" for m in ms_all) else \
            "split" if deal.outcome == "split" else "mixed"
        record(db, deal, actor, "settled", "refunded" if deal.outcome == "refunded" else "released")
        record(db, deal, actor, "closed", "closed", outcome=deal.outcome)
        tell(db, deal, ("buyer", "seller"), "escrow_closed", "A deal is finished", but=actor)
        return
    if deal.state in ("released", "disputed", "settling"):  # settling: a returned payout was paid again (C4)
        if deal.state == "disputed" and titlemove.agreed_share(deal) and \
                not any((m.payout or {}).get("buyer_refund") for m in ms_all):
            titlemove.on_paid(db, deal)  # the dispute was decided wholly for the seller: the price was paid
        deal.outcome = deal.outcome or "resolved"
        record(db, deal, actor, "closed", "closed", outcome=deal.outcome)
        tell(db, deal, ("buyer", "seller"), "escrow_closed", "A deal is finished", but=actor)
