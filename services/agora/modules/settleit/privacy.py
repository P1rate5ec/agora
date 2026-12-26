"""Data export and account deletion for Settle It."""
from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import common as c
from .models import SIClaim, SIDispute, SIResponse, SIResult, SITest


def _involving(db: Session, user_id: str) -> list[SIDispute]:
    return list(db.execute(select(SIDispute).where(or_(SIDispute.party_a_id == user_id, SIDispute.party_b_id == user_id,
                                                       SIDispute.lab_user_id == user_id))).scalars().all())


def export_for(db: Session, user_id: str) -> dict[str, Any]:
    ds = _involving(db, user_id)
    claims = db.execute(select(SIClaim).where(SIClaim.user_id == user_id)).scalars().all()
    resp = db.execute(select(SIResponse).where(SIResponse.user_id == user_id)).scalars().all()
    tests = db.execute(select(SITest).where(SITest.proposed_by == user_id)).scalars().all()
    results = db.execute(select(SIResult).where(SIResult.lab_user_id == user_id)).scalars().all()
    answers = []
    for d in ds:
        r = c.result_of(db, d.id)
        if r and c.is_party(d, user_id) and (mine := (r.answers or {}).get(c.slot(d, user_id))):
            answers.append({"dispute_id": d.id, **mine})
    return {
        # a lab that was only proposed (never asked) has not been told about the dispute
        "disputes": [{"id": d.id, "topic": d.topic, "status": d.status,
                      "role": "party" if c.is_party(d, user_id) else "lab"} for d in ds if c.can_see(d, user_id)],
        "claims": [{"dispute_id": x.dispute_id, "claim": x.claim, "would_change_mind": x.would_change_mind,
                    "prediction": x.prediction} for x in claims],
        "tests_proposed": [{"dispute_id": t.dispute_id, "version": t.version, "protocol": t.protocol,
                            "outcomes": t.success_criteria} for t in tests],
        "results_recorded": [{"dispute_id": r.dispute_id, "outcome": r.outcome, "observations": r.observations,
                              "evidence_url": r.evidence_url} for r in results],
        "result_answers": answers,
        "responses": [{"dispute_id": r.dispute_id, "text": r.text} for r in resp],
    }


def delete_for(db: Session, user_id: str) -> None:
    """Remove the member's own words; keep sealed fingerprints and the other side's words. Open disputes where they
    were a party are cancelled; a test they were running goes back to choosing a runner."""
    for d in _involving(db, user_id):
        if not c.is_party(d, user_id):  # they were (or were to be) the runner
            if d.status in ("sealed", "lab_pending", "running"):
                c.clear_runner(db, d)
                for uid in c.parties(d):
                    c.tell(db, d, uid, "settleit.lab_declined", "The person chosen to run your test left")
            else:
                d.lab_user_id = "deleted:runner"
            continue
        slot = c.slot(d, user_id)
        ghost, them = f"deleted:{slot.lower()}", c.other(d, user_id)
        was_open = d.status in c.OPEN_STATES
        if was_open:
            c.end_payment(db, d)
        if d.status != "resulted":
            d.status, d.deadline_at = "cancelled", None
            if slot == "A":
                d.topic = "(removed)"
        for t in db.execute(select(SITest).where(SITest.dispute_id == d.id)).scalars():
            if t.proposed_by == user_id:
                t.proposed_by = ghost
                if t.version != d.sealed_version:
                    t.protocol, t.success_criteria, t.inconclusive_criteria = "", {}, ""
            t.signed_by = [ghost if u == user_id else u for u in t.signed_by]
        for x in db.execute(select(SIClaim).where(SIClaim.dispute_id == d.id, SIClaim.user_id == user_id)).scalars():
            x.claim = x.would_change_mind = x.prediction = ""
            x.user_id = ghost
        for x in db.execute(select(SIResponse).where(SIResponse.dispute_id == d.id, SIResponse.user_id == user_id)).scalars():
            x.text, x.user_id = "", ghost
        r = c.result_of(db, d.id)
        if r:
            if slot in (r.answers or {}):
                r.answers = {**r.answers, slot: {**r.answers[slot], "reason": ""}}
            if r.lab_user_id == user_id:
                r.lab_user_id = ghost
        if slot == "A":
            d.party_a_id = ghost
        else:
            d.party_b_id = ghost
        for col in ("lab_user_id", "lab_proposed_by", "cancel_requested_by"):
            if getattr(d, col) == user_id:
                setattr(d, col, ghost if col == "lab_user_id" else None)
        d.lab_approved_by = [u for u in d.lab_approved_by if u != user_id]
        d.publish_consent = []
        if was_open:
            c.tell(db, d, them, "settleit.cancelled", "A disagreement was cancelled because an account was closed")
    db.flush()
