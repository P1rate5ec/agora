"""The owner's review of drafts from outside AIs: what they see, editing, approving, and carrying out the kinds this
module owns (questions, answers, Home posts; drafts.execute)."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group
from agora.core.notify import notify

from . import drafts
from .models import ByoAgent
from .oauth_urls import link

log = logging.getLogger("agora.byoagent")
LABELS = {"post": "Post in a group", "connect_request": "Send a connect request", "question": "Ask a question",
          "answer": "Answer a question", "home_post": "Post on Home"}
_FAILED = "byoagent.draft_failures"  # Session.info key: why an approved draft could not be carried out in this request


def _names(db: Session, owner_id: str) -> dict[str, str]:
    return dict(db.execute(select(ByoAgent.id, ByoAgent.name).where(ByoAgent.owner_id == owner_id)).all())  # type: ignore[arg-type]


def _basic_view(db: Session, row: Any, agent_name: str) -> dict[str, Any]:
    """The shared approval view, for a server whose agents module does not offer it."""
    p, target = row.payload or {}, None
    if row.action == "post":
        group = db.get(Group, str(p.get("group_id") or ""))
        target = {"kind": "group", "id": p.get("group_id"), "name": group.name if group else "a group", "topic": p.get("topic")}
    elif p.get("target_user_id"):
        from agora.modules.profile import api as profile

        uid = str(p["target_user_id"])
        target = {"kind": "person", "id": uid, "topic": None,
                  "name": profile.visible_names(db, [uid], row.owner_id).get(uid) or "A member who is not available"}
    return {"id": row.id, "action": row.action, "status": row.status, "text": p.get("text"), "target": target,
            "agent": {"name": agent_name, "is_external": True}, "created_at": row.created_at, "expires_at": row.expires_at, "fail_reason": None}


def _context(db: Session, row: Any) -> dict[str, Any] | None:
    """The question an answer is for, by title."""
    if row.action != "answer":
        return None
    from agora.modules.questions import api as questions

    qid, read = str((row.payload or {}).get("question_id") or ""), getattr(questions, "read_question", None)
    try:
        q = read(db, row.owner_id, qid) if read else None
    except HTTPException:
        q = None
    return {"kind": "question", "id": qid, "title": (q or {}).get("title") or "A question that is no longer available", "url": link(f"/questions/{qid}")}


def view(db: Session, row: Any, agent_name: str) -> dict[str, Any]:
    from agora.modules.agents import approvals

    shared = getattr(approvals, "public_view", None)
    out = shared(db, row) if shared else _basic_view(db, row, agent_name)
    out["agent"] = {"name": agent_name, "is_external": True}
    if row.action in LABELS:
        out.update(action_label=LABELS[row.action], editable=out["status"] == "pending")
    return {**out, "context": _context(db, row), "payload": row.payload}  # payload: for older clients; screens show `text` and `target`


def listing(db: Session, owner_id: str, status: str) -> list[dict[str, Any]]:
    from agora.modules.agents.models import Approval

    names = _names(db, owner_id)
    if not names:
        return []
    stmt = select(Approval).where(Approval.owner_id == owner_id, Approval.agent_id.in_(names), Approval.status == status)
    if status == "pending":
        stmt = stmt.where(Approval.expires_at > utcnow())
    rows = db.execute(stmt.order_by(Approval.created_at.desc()).limit(100)).scalars().all()
    return [view(db, r, names[r.agent_id]) for r in rows]


def failure(db: Session, approval_id: str) -> str | None:
    return db.info.get(_FAILED, {}).pop(approval_id, None)


def decide(db: Session, owner_id: str, approval_id: str, approve: bool, text: str | None = None) -> dict[str, Any]:
    """Approve (with the owner's edits) or reject. A draft that cannot be carried out raises, so the request rolls
    back and the draft stays waiting."""
    from agora.modules.agents import personal
    from agora.modules.agents.models import Approval

    row = db.get(Approval, approval_id)
    if row is None or row.owner_id != owner_id or row.agent_id not in _names(db, owner_id):
        raise NotFound("draft not found")
    if text is not None and not text.strip():
        raise BadRequest("the text is empty; write something or reject the draft")
    row = personal.decide(db, owner_id, approval_id, approve, text.strip() if approve and text else None)
    if (why := failure(db, approval_id)) is not None:
        raise BadRequest(why)
    return {"id": row.id, "status": row.status, "fail_reason": None}


def carry_out(db: Session, payload: dict[str, Any]) -> None:
    """For `agents.approval_approved`: do the kinds this module owns. Events never fail the publisher, so a failure is
    left for `decide` to raise, and the owner is told when the approval came through another screen."""
    action = str(payload.get("action") or "")
    if action not in drafts.OWN_ACTIONS:
        return
    owner_id, approval_id = payload["owner_id"], payload["approval_id"]
    try:
        with db.begin_nested():
            drafts.execute(db, owner_id, action, payload.get("payload") or {})
            return
    except HTTPException as exc:
        why = exc.detail if exc.status_code < 500 and isinstance(exc.detail, str) else "This can't be done right now. Try again later."
    except Exception:
        log.exception("an approved draft could not be carried out")
        why = "This can't be done right now. Try again later."
    db.info.setdefault(_FAILED, {})[approval_id] = why
    notify(db, owner_id, "byoagent.draft_failed", "A draft you approved could not be sent", why, {"approval_id": approval_id})
