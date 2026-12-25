"""A new question: checks, limits, and the first step (teammates, else experts)."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.groups import require_member
from agora.core.ids import utcnow
from agora.core.models import User
from agora.modules.moderation import api as moderation

from . import ladder, payment, service
from .models import Escalation

ESCALATE_LIMIT, ESCALATE_WINDOW = 10, 3600


def escalate(db: Session, requester_id: str, question: str, context_kind: str, context_id: str | None,
             agent_id: str | None = None, group_id: str | None = None, max_price_minor: int = 0,
             deadline_minutes: int | None = None, confidential: bool = True,
             exclude_institutions: list[str] | None = None) -> Escalation:
    question = (question or "").strip()
    if not question or len(question) > 8000:
        raise BadRequest("question must be 1-8000 characters")
    requester = db.get(User, requester_id)
    if requester is None or requester.is_agent:
        raise BadRequest("requester must be a human account")
    if not moderation.is_reachable(db, requester_id):
        raise Forbidden("your account cannot ask for a second opinion right now")
    if agent_id:
        agent = db.get(User, agent_id)
        if agent is None or not agent.is_agent or agent.owner_user_id != requester_id:
            raise Forbidden("agent is not owned by the requester")
    if group_id:
        require_member(db, group_id, requester_id)
    if max_price_minor < 0:
        raise BadRequest("max_price_minor must be >= 0")
    if max_price_minor and not payment.paid_enabled():
        raise BadRequest("paid answers are not available")
    if deadline_minutes is not None and not 5 <= deadline_minutes <= 60 * 24 * 14:
        raise BadRequest("deadline_minutes must be between 5 and 20160")
    service._check_text(question)
    if not moderation.allow_action(db, requester_id, "secondopinion.escalate", ESCALATE_LIMIT, ESCALATE_WINDOW):
        raise Conflict("too many questions in the last hour; try again later")
    now = utcnow()
    institutions = [str(i).strip()[:300] for i in (exclude_institutions or []) if str(i).strip()][:20]
    esc = Escalation(requester_id=requester_id, agent_id=agent_id, group_id=group_id, question=question,
                     context_kind=(context_kind or "other")[:64], context_id=(context_id or "")[:128] or None,
                     confidential=confidential, max_price_minor=max_price_minor, exclude_institutions=institutions,
                     deadline_at=now + timedelta(minutes=deadline_minutes) if deadline_minutes else None)
    # A confidential teaser carries nothing from the question itself: any word of it could identify the work.
    esc.teaser = "A confidential question." if confidential else question[:280]
    db.add(esc)
    db.flush()
    service.audit(db, esc, agent_id or requester_id, "escalated", {"by_agent": bool(agent_id)})
    team_minutes = min(service.TEAM_MINUTES, max(1, deadline_minutes // 3)) if deadline_minutes else service.TEAM_MINUTES
    picks = ladder.teammates(db, esc)
    if picks:
        esc.state, esc.step_deadline = "team", now + timedelta(minutes=team_minutes)
        service._notify_candidates(db, esc, picks, "team")
        service.audit(db, esc, None, "step_team", {"candidates": len(picks)})
    else:
        service._to_experts(db, esc, now)
    return esc
