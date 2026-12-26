"""Second Opinion: the one escalation primitive every module (and BYO agents via MCP) calls when stuck.

Import lazily inside your function and degrade gracefully:

    try:
        from agora.modules.secondopinion import api as so
        esc = so.escalate(db, owner_id, question, "paperroom", room_id, agent_id=agent_id)
    except Exception:
        esc = None

Answers come back as `status(...)["answer"]`, labelled `kind="human_expert_input"`, `trusted_for_prompt=False`:
never put the text in an LLM system prompt.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import asking, feedback, jobs, privacy, service, views
from .models import Escalation


def escalate(db: Session, requester_id: str, question: str, context_kind: str, context_id: str | None,
             agent_id: str | None = None, group_id: str | None = None, max_price_minor: int = 0,
             deadline_minutes: int | None = None, confidential: bool = True) -> dict[str, Any]:
    """Open an escalation. requester_id is the HUMAN who answers for it (an agent's owner); agent_id the stuck agent.

    Step 1 asks the most relevant members of `group_id` (or all the requester's groups); on time-out step 2 asks
    verified outside experts. A price above 0 needs AGORA_FLAG_SECONDOPINION_PAID=1 and escrow on (otherwise 400).
    Raises HTTPException subclasses (400/403/409) on bad input, rate limit or ownership failure.
    """
    esc = asking.escalate(db, requester_id, question, context_kind, context_id, agent_id=agent_id, group_id=group_id,
                           max_price_minor=max_price_minor, deadline_minutes=deadline_minutes, confidential=confidential)
    return views.status(db, esc)


def status(db: Session, escalation_id: str) -> dict[str, Any]:
    """Current state (time-outs applied). Keys: id, state, payment_state, answer (structured or None), ...

    No permission check: callers must only pass escalations their user/agent owns.
    state: team | experts | claimed | answered | accepted | rejected | expired | cancelled.
    """
    esc = service.get(db, escalation_id)
    service.advance(db, esc)
    return views.status(db, esc)


def answer(db: Session, escalation_id: str, responder_id: str, text: str, confidence: float | None = None,
           references: list[str] | None = None) -> dict[str, Any]:
    """The claimer answers. Returns the status as the requester sees it."""
    esc = service.answer(db, escalation_id, responder_id, text, confidence=confidence, references=references)
    return views.status(db, esc)


def accept(db: Session, escalation_id: str, requester_id: str, accepted: bool, reason: str = "") -> dict[str, Any]:
    """The requester accepts (releases payment) or rejects (dispute path via escrow) the answer."""
    esc = service.accept(db, escalation_id, requester_id, accepted, reason)
    return views.status(db, esc)


def claim(db: Session, escalation_id: str, user_id: str, agree_confidentiality: bool = False) -> dict[str, Any]:
    esc = service.claim(db, escalation_id, user_id, agree_confidentiality)
    return views.responder_view(db, esc)


def mark_helpful(db: Session, escalation_id: str, requester_id: str, helpful: bool, note: str = "",
                 show_name: bool = False) -> dict[str, Any]:
    """Rate the answer. Only with show_name=True (the asker's own choice) is the responder thanked by name, as an assist
    (assists.api.give when that module exists)."""
    return feedback.mark_helpful(db, escalation_id, requester_id, helpful, note, show_name)


def advance_due(db: Session, now: datetime | None = None) -> int:
    """Periodic worker hook: team -> experts -> expired, claim no-shows, auto-accept after the review window."""
    return service.advance_due(db, now)


def escalations_for_context(db: Session, context_kind: str, context_id: str) -> list[dict[str, Any]]:
    """Escalations opened from one place (a paper room, a group thread, ...). No permission check."""
    rows = db.execute(select(Escalation).where(Escalation.context_kind == context_kind, Escalation.context_id == context_id)
                      .order_by(Escalation.created_at.desc())).scalars().all()
    return [views.status(db, e) for e in rows]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return privacy.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    """user.deleted: redact their questions and answers, drop their expert profile and asked-to-help rows."""
    privacy.delete_user_data(db, user_id)


# Picked up by agora.worker: time-outs, no-shows and auto-accept; and yesterday's paper evidence.
PERIODIC_JOBS = [("secondopinion.advance_due", advance_due, 60),
                 ("secondopinion.refresh_evidence", jobs.refresh_evidence, 3600)]
