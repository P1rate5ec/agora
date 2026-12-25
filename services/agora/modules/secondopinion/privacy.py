"""Export, deletion and loss of standing: every table, both sides."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import payment, service, views
from .models import Answer, AuditEvent, Candidate, Escalation, Expert

GONE = "[deleted]"


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    mine = db.execute(select(Escalation).where(Escalation.requester_id == user_id)).scalars().all()
    answers = db.execute(select(Answer).where(Answer.responder_id == user_id)).scalars().all()
    ex = db.execute(select(Expert).where(Expert.user_id == user_id)).scalar_one_or_none()
    asked = db.execute(select(Candidate).where(Candidate.user_id == user_id)).scalars().all()
    acts = db.execute(select(AuditEvent).where(AuditEvent.actor_id == user_id)).scalars().all()
    return {
        "escalations": [{**views.status(db, e), "exclude_institutions": e.exclude_institutions,
                         "decision_reason": e.decision_reason} for e in mine],
        "answers_given": [{"escalation_id": a.escalation_id, "text": a.text, "confidence": a.confidence,
                           "references": a.references, "at": a.created_at.isoformat() if a.created_at else None}
                          for a in answers],
        "asked_to_help": [{"escalation_id": c.escalation_id, "step": c.step, "status": c.status} for c in asked],
        "actions": [{"escalation_id": a.escalation_id, "action": a.action, "at": a.created_at.isoformat()} for a in acts],
        "expert_profile": None if ex is None else {
            "fields": ex.fields, "price_minor": ex.price_minor, "currency": ex.currency, "available": ex.available,
            "availability_note": ex.availability_note, "institution": ex.institution,
            "accepts_confidential": ex.accepts_confidential, "weekly_cap": ex.weekly_cap, "evidence": ex.evidence,
            "answers": ex.answers_count, "accepted": ex.accepted_count, "rejected": ex.rejected_count},
    }


def withdraw_user(db: Session, user_id: str) -> None:
    """Banned, deactivated or deleted: their open questions end, and anything they were asked or had taken moves on.
    State-based, so running it twice does nothing the second time."""
    for e in db.execute(select(Escalation).where(Escalation.requester_id == user_id,
                                                 Escalation.state.in_(service.OPEN_STATES))).scalars().all():
        e = service.lock(db, e.id)
        if e.state in service.OPEN_STATES:
            service._cancel(db, e, None)
    for e in db.execute(select(Escalation).where(Escalation.claimed_by == user_id,
                                                 Escalation.state == "claimed")).scalars().all():
        service.release(db, e.id, user_id)
    rows = db.execute(select(Candidate).where(Candidate.user_id == user_id, Candidate.status == "notified")).scalars().all()
    for c in rows:
        e = service.lock(db, c.escalation_id)
        c.status = "closed"
        db.flush()
        service.settle(db, e)


def delete_user_data(db: Session, user_id: str) -> None:
    """Redact their questions (and the answers to them) and their answers, drop their profile and asked-to-help rows;
    the audit trail keeps its shape for counterparties but no longer names them."""
    withdraw_user(db, user_id)
    for e in db.execute(select(Escalation).where(Escalation.requester_id == user_id)).scalars().all():
        e.question, e.teaser, e.decision_reason = GONE, GONE, ""
        e.context_id, e.group_id, e.exclude_institutions = None, None, []
        payment.release_reservation(db, e, "requester deleted")
        for a in db.execute(select(Answer).where(Answer.escalation_id == e.id)).scalars():
            a.text, a.references = GONE, []
    for a in db.execute(select(Answer).where(Answer.responder_id == user_id)).scalars():
        a.text, a.references = GONE, []
    for row in db.execute(select(Expert).where(Expert.user_id == user_id)).scalars():
        db.delete(row)
    for c in db.execute(select(Candidate).where(Candidate.user_id == user_id)).scalars():
        db.delete(c)
    for ev in db.execute(select(AuditEvent).where(AuditEvent.actor_id == user_id)).scalars():
        ev.actor_id = None
    db.flush()
