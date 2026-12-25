"""What a member sees of an approval: plain words, people and groups by name, never a raw payload.

One shape for `GET /v1/agents/approvals` and `GET /v1/byoagent/approvals` (use `approvals.public_view`).
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.ids import utcnow
from agora.core.models import Group

from .models import Agent, Approval

ACTION_LABELS = {"post": "Post in a group", "intro_note": "Send a connect request with an intro note",
                 "connect_request": "Send a connect request", "accept_request": "Accept a connect request",
                 "spend": "Spend money"}
TEXT_ACTIONS = frozenset({"post", "intro_note", "connect_request"})  # the member may edit the text before approving
EXPIRED = "This draft was not answered in time. Ask your AI agent to draft it again."


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def iso(dt: datetime | None) -> str | None:
    dt = aware(dt)
    return dt.isoformat() if dt is not None else None


def is_expired(row: Approval) -> bool:
    exp = aware(row.expires_at)
    return row.status == "expired" or (row.status == "pending" and exp is not None and exp <= utcnow())


def person_name(db: Session, user_id: str, viewer_id: str) -> str | None:
    """The person's name as `viewer_id` may see it, or None (blocked, gone, or not visible to them)."""
    from agora.modules.profile import api as profile_api

    return profile_api.visible_names(db, [user_id], viewer_id).get(user_id)


def _target(db: Session, row: Approval) -> dict[str, Any] | None:
    p = row.payload or {}
    if row.action == "post" and p.get("group_id"):
        gid = str(p["group_id"])
        group = db.get(Group, gid)
        known = group is not None and core_groups.is_member(db, gid, row.owner_id)
        return {"kind": "group", "id": gid, "name": group.name if known and group else "A group you are no longer in",
                "topic": p.get("topic") or "general"}
    person = p.get("target_user_id") or p.get("from_user_id") or p.get("counterparty_id")
    if person:
        uid = str(person)
        return {"kind": "person", "id": uid, "name": person_name(db, uid, row.owner_id) or "A member who is not available",
                "topic": None}
    return None


def _agent(db: Session, row: Approval) -> dict[str, Any]:
    if not row.agent_id:
        return {"name": "Your AI agent", "is_external": False}
    own = db.get(Agent, row.agent_id)
    if own is not None:
        return {"name": own.name, "is_external": False}
    # An outside AI is registered in another module; the draft may carry its name, else that module is asked.
    name = (row.payload or {}).get("agent_name")
    if not name:
        name = _external_name(db, row)
    return {"name": name or "An outside AI", "is_external": True}


def _external_name(db: Session, row: Approval) -> str | None:
    from fastapi import HTTPException

    try:
        from agora.modules.byoagent import api as byo

        fn = getattr(byo, "agent_name", None)
        if fn is not None:
            return fn(db, row.agent_id, row.owner_id)
    except (ImportError, HTTPException):  # not installed, or switched off
        pass
    return None


def _text(row: Approval) -> str | None:
    p = row.payload or {}
    if row.action == "spend":
        try:
            amount = f"{int(p.get('amount_minor') or 0) / 100:.2f}"
        except (TypeError, ValueError):
            amount = "an unknown amount"
        currency = str(p.get("currency") or "").upper()
        why = str(p.get("reason") or p.get("purpose") or "")
        return f"Pay {amount}{' ' + currency if currency else ''}" + (f": {why}" if why else "")
    text = p.get("text")
    return str(text) if text else None


def fail_reason(db: Session, row: Approval) -> str | None:
    """Why approving would not work right now, in plain words (checked live), or None."""
    from fastapi import HTTPException

    from . import approvals

    if is_expired(row):
        return EXPIRED
    if row.status != "pending":
        return None
    try:
        approvals.reauthorize(db, row)
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, str) else "this agent is not available right now"
        return detail[:1].upper() + detail[1:] + ("" if detail.endswith(".") else ".")
    return None


def public_view(db: Session, row: Approval) -> dict[str, Any]:
    """{id, action, action_label, status, text, editable, target, agent, created_at, expires_at, fail_reason}.
    status: pending | approved | rejected | expired. Only for the approval's owner (names are as they may see them)."""
    status = "expired" if is_expired(row) else row.status
    return {"id": row.id, "action": row.action, "action_label": ACTION_LABELS.get(row.action, "Do something for you"),
            "status": status, "text": _text(row), "editable": status == "pending" and row.action in TEXT_ACTIONS,
            "target": _target(db, row), "agent": _agent(db, row), "created_at": iso(row.created_at),
            "expires_at": iso(row.expires_at), "fail_reason": fail_reason(db, row)}


def listing(db: Session, owner_id: str, status: str | None = "pending", agent_ids: list[str] | None = None,
            limit: int = 100) -> list[dict[str, Any]]:
    """The owner's approvals as views, newest first. status: pending | approved | rejected | expired | None (all)."""
    stmt = select(Approval).where(Approval.owner_id == owner_id)
    if agent_ids is not None:
        stmt = stmt.where(Approval.agent_id.in_(agent_ids))
    now = utcnow()
    if status == "pending":
        stmt = stmt.where(Approval.status == "pending", Approval.expires_at > now)
    elif status == "expired":
        stmt = stmt.where((Approval.status == "expired") | ((Approval.status == "pending") & (Approval.expires_at <= now)))
    elif status:
        stmt = stmt.where(Approval.status == status)
    rows = db.execute(stmt.order_by(Approval.created_at.desc()).limit(limit)).scalars().all()
    return [public_view(db, r) for r in rows]
