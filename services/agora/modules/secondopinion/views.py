"""Serialisation: full status for callers, viewer-filtered views for routes.

Each view says who the viewer is here (`role`) and which actions the API would accept right now (`actions`)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User
from agora.modules.moderation import api as moderation

from . import ladder, payment
from .models import Answer, AuditEvent, Candidate, Escalation
from .service import ANSWER_NOTICE, OPEN_STATES, aware, candidate_row

NOT_ADVICE = "Peer expert input, not professional, medical or legal advice."


def _iso(dt) -> str | None:
    return aware(dt).isoformat() if dt else None


def structured_answer(db: Session, esc: Escalation, reveal: bool = True) -> dict[str, Any] | None:
    ans = db.execute(select(Answer).where(Answer.escalation_id == esc.id).order_by(Answer.created_at.desc())
                     ).scalars().first()
    if ans is None:
        return None
    out: dict[str, Any] = {
        "kind": "human_expert_input", "trusted_for_prompt": False, "notice": ANSWER_NOTICE,
        "step": esc.claimed_step, "confidence": ans.confidence, "references": list(ans.references or []),
        "responder": ladder.credentials(db, ans.responder_id, esc.question), "answered_at": _iso(ans.created_at),
        "text": None, "withheld": None,
    }
    if reveal:
        out["text"] = ans.text
    else:
        out["withheld"] = "fund the deal to read the answer (paid on acceptance; Agora does not hold the funds)"
    return out


def _ended_why(db: Session, esc: Escalation) -> str | None:
    if esc.state != "expired":
        return None
    row = db.execute(select(AuditEvent).where(AuditEvent.escalation_id == esc.id, AuditEvent.action == "expired")
                     ).scalars().first()
    return str((row.details or {}).get("why") or "") if row else None


def _requester_actions(esc: Escalation) -> list[str]:
    acts: list[str] = []
    if esc.state in OPEN_STATES:
        acts.append("cancel")
    if esc.state == "answered":
        acts.append("accept")
    if esc.state in ("answered", "accepted", "rejected") and esc.claimed_by and esc.helpful is None:
        acts.append("helpful")
    if esc.claimed_by:
        acts.append("report")
    if esc.payment_state == "needs_human_approval" and payment.paid_enabled():
        acts.append("approve_spend")
    return acts


def status(db: Session, esc: Escalation) -> dict[str, Any]:
    """Full status for the requester or the calling module (no permission check here)."""
    reveal = esc.price_minor <= 0 or payment.is_funded(db, esc.deal_id)
    n_cand = len(db.execute(select(Candidate.id).where(Candidate.escalation_id == esc.id)).all())
    return {
        "id": esc.id, "state": esc.state, "requester_id": esc.requester_id, "agent_id": esc.agent_id,
        "group_id": esc.group_id, "context_kind": esc.context_kind, "context_id": esc.context_id,
        "question": esc.question, "confidential": esc.confidential, "max_price_minor": esc.max_price_minor,
        "price_minor": esc.price_minor, "currency": esc.currency, "payment_state": esc.payment_state,
        "payment": payment.release_steps(db, esc) if esc.deal_id else None,
        "deadline_at": _iso(esc.deadline_at), "step_deadline": _iso(esc.step_deadline), "candidates_asked": n_cand,
        "claimed_step": esc.claimed_step, "claimed": esc.claimed_by is not None, "review_until": _iso(esc.review_until),
        "answered_at": _iso(esc.answered_at), "accepted": esc.accepted, "accepted_by": esc.accepted_by,
        "helpful": esc.helpful, "ended_why": _ended_why(db, esc),
        "answer": structured_answer(db, esc, reveal=reveal), "created_at": _iso(esc.created_at),
        "role": "requester", "actions": _requester_actions(esc), "not_advice": NOT_ADVICE,
    }


def _open_to(db: Session, esc: Escalation, cand: Candidate) -> bool:
    """Still asked, still open, asker and team still there. Blocks and mutes are NOT looked at: the helper would see the
    question close after blocking the person who asked it (privacy.asker_blocked and claim apply them)."""
    due = aware(esc.step_deadline)
    return (cand.status == "notified" and esc.state == cand.step and (due is None or due > utcnow())
            and moderation.is_reachable(db, esc.requester_id)
            and (cand.step != "team" or ladder.is_teammate(db, esc, cand.user_id)))


def teaser_view(db: Session, esc: Escalation, cand: Candidate) -> dict[str, Any]:
    """What an asked teammate/expert sees before claiming. Nothing of a confidential question is in it."""
    is_open = _open_to(db, esc, cand)
    teaser = esc.teaser if is_open else "This question is no longer open."
    if is_open and esc.confidential:
        topic = (cand.why or {}).get("topic")
        teaser = f"A confidential question in {topic}." if topic else "A teammate has a confidential question."
    return {"id": esc.id, "state": esc.state if is_open else "closed", "step": cand.step, "your_status": cand.status,
            "teaser": teaser, "confidential": esc.confidential,
            "question": esc.question if is_open and not esc.confidential else None,
            "price_minor": (cand.why or {}).get("price_minor", 0),
            "step_deadline": _iso(esc.step_deadline) if is_open else None, "created_at": _iso(cand.created_at),
            "requires_confidentiality": esc.confidential, "role": "candidate",
            "actions": ["claim", "decline", "report"] if is_open else []}


def responder_view(db: Session, esc: Escalation) -> dict[str, Any]:
    """What the claimer sees: the full question (after agreeing to confidentiality), not the payment internals."""
    gone = esc.state == "cancelled"
    actions = ["answer", "release", "report"] if esc.state == "claimed" and not gone else ["report"]
    return {"id": esc.id, "state": esc.state, "question": None if gone else esc.question,
            "confidential": esc.confidential, "confidentiality_agreed": esc.confidentiality_agreed,
            "closed_note": "The person who asked cancelled this question, so it is no longer shown." if gone else None,
            "price_minor": esc.price_minor, "currency": esc.currency, "payment_state": esc.payment_state,
            "step_deadline": _iso(esc.step_deadline), "accepted": esc.accepted, "helpful": esc.helpful,
            "answered_at": _iso(esc.answered_at), "created_at": _iso(esc.created_at),
            "answer": structured_answer(db, esc, reveal=True), "role": "helper", "actions": actions,
            "not_advice": NOT_ADVICE}


def view_for(db: Session, esc: Escalation, viewer_id: str) -> dict[str, Any] | None:
    if viewer_id == esc.requester_id or viewer_id == esc.agent_id:
        return status(db, esc)
    viewer = db.get(User, viewer_id)
    if viewer is not None and viewer.is_agent and viewer.owner_user_id == esc.requester_id:
        return status(db, esc)
    if viewer_id == esc.claimed_by:
        return responder_view(db, esc)
    cand = candidate_row(db, esc, viewer_id)
    if cand is not None:
        return teaser_view(db, esc, cand)
    return None
