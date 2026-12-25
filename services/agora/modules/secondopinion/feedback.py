"""What people say afterwards: the asker's one-time "it helped", and reports from either side."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound
from agora.modules.moderation import api as moderation

from . import ladder, service
from .models import AuditEvent

REPORT_LIMIT = 5  # per day


def mark_helpful(db: Session, escalation_id: str, requester_id: str, helpful: bool, note: str = "") -> dict[str, Any]:
    esc = service.lock(db, escalation_id)
    if esc.requester_id != requester_id:
        raise NotFound("escalation not found")
    if esc.state not in ("answered", "accepted", "rejected") or not esc.claimed_by:
        raise Conflict("nothing to rate yet")
    if esc.helpful is not None:  # once: a second tap must not give a second assist
        raise Conflict("you already rated this answer")
    note = (note or "").strip()[:1000]
    if note:
        service._check_text(note)
    esc.helpful = helpful
    assist_id = None
    if helpful and ladder.can_contact(db, requester_id, esc.claimed_by):
        text = f"Answered my Second Opinion question and unblocked my work. {note}".strip()
        assist_id = _give_assist(db, requester_id, esc.claimed_by, text, esc.id)
    service.audit(db, esc, requester_id, "rated", {"helpful": helpful, "assist": bool(assist_id)})
    return {"helpful": helpful, "assist_id": assist_id}


def _give_assist(db: Session, giver: str, receiver: str, text: str, context_id: str) -> str | None:
    try:
        from agora.modules.assists import api as assists

        with db.begin_nested():
            res = assists.give(db, giver, receiver, text, context_kind="secondopinion", context_id=context_id)
    except Exception:  # noqa: BLE001 - assists is off or refused: the rating still counts
        return None
    return res.get("id") if isinstance(res, dict) else (str(res) if res else None)


def report(db: Session, escalation_id: str, user_id: str, reason: str, details: str) -> str:
    """The asker reports the person who answered; a helper reports the question (without learning who asked)."""
    esc = service.get(db, escalation_id)
    seen = db.execute(select(AuditEvent.id).where(AuditEvent.escalation_id == esc.id, AuditEvent.actor_id == user_id,
                                                  AuditEvent.action == "reported")).first()
    if seen:
        raise Conflict("you already reported this")
    if not moderation.allow_action(db, user_id, "secondopinion.report", REPORT_LIMIT, 86400):
        raise Conflict("too many reports today; contact support")
    ref = f"secondopinion:{esc.id}"
    if user_id == esc.requester_id:
        if not esc.claimed_by:
            raise Conflict("there is no one to report yet; you can cancel the question")
        rid = moderation.report(db, user_id, "user", esc.claimed_by, reason, f"{ref} {details}".strip())
    else:
        rid = moderation.system_report(db, "other", ref, reason, details, target_user_id=esc.requester_id)
    service.audit(db, esc, user_id, "reported", {})
    return rid
