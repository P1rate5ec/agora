"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import SIClaim, SIDispute, SIResponse, SIResult, SITest


def _unpublish(db: Session, d: Any, reason: str) -> None:
    d.publish_blocked, d.publish_consent = True, []


def _stays(db: Session, d: Any) -> None:
    d.reports = 0


def _words(db: Session, d: Any) -> dict[str, Any]:
    from sqlalchemy import select

    out: dict[str, Any] = {"topic": d.topic, "note on the payment": d.escrow_note}
    for i, c in enumerate(db.scalars(select(SIClaim).where(SIClaim.dispute_id == d.id).order_by(SIClaim.created_at)), 1):
        out[f"side {i}"] = "\n".join(t for t in (c.claim, c.prediction, c.would_change_mind) if t)
    return out


SURFACES = [
    Surface("record", "Settle It record", SIDispute, text=("topic", "escrow_note"), read=_words, author="party_a_id",
            aliases=("settleit",), hide=_unpublish, keep=("publish_blocked", "publish_consent"), settle=_stays,
            other={"source_ref": "a reference", "lab_approved_by": "ids", "publish_consent": "ids"}),
    Surface("claim", "Claim in Settle It", SIClaim, text=("claim", "would_change_mind", "prediction"), author="user_id",
            within=("record", "dispute_id")),
    Surface("test", "Test in Settle It", SITest, text=("protocol", "success_criteria", "inconclusive_criteria"), author="proposed_by",
            fixed="Both sides signed this test, so it stays. Take the record down, or act on the account.", other={"signed_by": "ids"},
            within=("record", "dispute_id")),
    Surface("result", "Result in Settle It", SIResult, text=("observations", "evidence_url", "answers"),
            wipe=("observations", "evidence_url", "answers.reason"), author="lab_user_id",
            within=("record", "dispute_id"),
            other={"outcome": "one of the test's agreed outcomes"}),
    Surface("response", "Response in Settle It", SIResponse, text=("text",), author="user_id",
            within=("record", "dispute_id")),
]
