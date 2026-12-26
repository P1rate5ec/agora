"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface, Waiting

from .models import EscrowDeal, EscrowDispute, EscrowDisputeNote, EscrowMilestone

SIGNED = "This is part of a deal both sides signed, so its words stay. Act on the account, or decide the dispute."


def _deal_maker(db: Session, m: Any) -> str | None:
    deal = db.get(EscrowDeal, m.deal_id)
    return deal.created_by if deal is not None else None


SURFACES = [
    Surface("deal", "Deal", EscrowDeal, text=("title", "description"), fixed=SIGNED,
            other={"meta": "states and ids", "descriptor": "payment data", "witness_script": "payment data", "address": "payment data"}),
    Surface("milestone", "Deal milestone", EscrowMilestone, text=("description", "evidence"), author=_deal_maker, fixed=SIGNED,
            other={"condition_params": "numbers and ids", "payout": "payment data"}),
    Surface("dispute", "Deal dispute", EscrowDispute, text=("statement",), author="opened_by", fixed=SIGNED,
            other={"resolution": "amounts and a decision"},
            within=("deal", "deal_id")),
    Surface("dispute_note", "Note in a dispute", EscrowDisputeNote, text=("text",), author="author_id", fixed=SIGNED,
            within=("deal", "deal_id"),
            other={"file_hashes": "fingerprints of files"}),
]
NOT_SHOWN = {
    "escrow_events": "the deal's own log", "escrow_spends": "payment data", "escrow_fees": "written by staff",
    "escrow_payouts": "payment data",
    "escrow_returns": "payment data",
}
WAITING = [Waiting("Disputes and held payments", EscrowDeal, lambda: [EscrowDeal.state.in_(("disputed", "funding_held"))],
                   href="/escrow-staff", since="updated_at")]
