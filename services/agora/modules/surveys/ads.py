"""Agora's review queue for survey-ads.

Policy (the founder, 2026-12-06): Agora is a free-speech haven. An ad is refused ONLY when it
- directly incites violence (`incites_violence`), or
- is illegal content that Agora cannot carry under Canadian law (`illegal`; see docs/surveys/AD_POLICY.md for the
  legal-floor list a lawyer must confirm). Unpopular, offensive or controversial views are NOT a reason to refuse.
A refused ad is refunded to the wallet that paid for it. Every decision is recorded with its reason.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import billing
from . import service as svc
from .models import Survey

REJECT_REASONS = {"incites_violence", "illegal"}


def queue(db: Session) -> list[dict]:
    rows = db.execute(select(Survey).where(Survey.review_status == "pending", Survey.status == "in_review").order_by(Survey.updated_at)).scalars()
    return [{"id": s.id, "title": s.title, "description": s.description, "sponsor_name": s.sponsor_name,
             "questions": s.questions, "payment_hold": s.payment_hold, "consent_text": s.consent_text, "targeting": s.targeting,
             "submitted_at": s.updated_at.isoformat() if s.updated_at else None,
             "policy": "Refuse only for direct incitement to violence or illegal content."} for s in rows]


def review(db: Session, survey_id: str, reviewer_id: str, decision: str, reason: str = "", note: str = "") -> dict:
    s = svc.get_survey(db, survey_id, lock=True)
    if s.review_status != "pending" or s.status != "in_review":
        raise Conflict("this ad is not waiting for review")
    if s.owner_id == reviewer_id:
        raise Forbidden("another moderator must review your own ad")
    if decision == "approve" and s.payment_hold == "open":
        raise Conflict("the payment for this ad is contested at the bank; decide once the bank has answered")
    if decision == "approve":
        s.review_status, s.review_reason, s.review_note = "approved", "", note[:2000]
        svc.go_live(s)
        notify(db, s.owner_id, "surveys.ad_approved", "Your sponsored survey is live", s.title, {"survey_id": s.id})
    elif decision == "reject":
        if reason not in REJECT_REASONS:
            raise BadRequest("an ad can only be refused for: " + ", ".join(sorted(REJECT_REASONS)))
        if len(note.strip()) < 10:
            raise BadRequest("say what in the ad breaks the rule (at least 10 characters)")
        s.review_status, s.review_reason, s.review_note, s.status = "rejected", reason, note[:2000], "rejected"
        refunded = billing.refund(db, s, "not approved")
        s.closes_at = utcnow()  # starts the retention clock
        notify(db, s.owner_id, "surveys.ad_rejected", "Your sponsored survey was not approved",
               f"Reason: {reason.replace('_', ' ')}. {note[:300]}" + (f" {billing.REFUND_TEXT[refunded]}" if refunded else ""),
               {"survey_id": s.id})
    else:
        raise BadRequest("decision must be approve or reject")
    db.flush()
    from agora.core import events
    events.publish(db, "surveys.ad_reviewed", {"survey_id": s.id, "decision": decision, "reason": s.review_reason,
                                               "reviewer_id": reviewer_id})
    return {"survey_id": s.id, "review_status": s.review_status, "status": s.status}
