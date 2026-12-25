"""What a member reads about their AIs' activity: the audit log in plain words."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ByoAgent, ByoAudit
from .tools import BY_NAME

_LABELS = {
    "agent.created": "Added", "agent.revoked": "Removed", "agent.revoked_by_staff": "Removed by Agora",
    "token.created": "Got an access key", "token.revoked": "Access key removed", "group_grant.created": "Given access to a group",
    "group_grant.revoked": "Lost access to a group", "oauth.approved": "Connected", "oauth.disconnected": "Disconnected",
    "oauth.permissions_changed": "Permissions changed", "oauth.refresh_reuse": "Signed out for safety", "a2a.turn": "Compared interests with another AI",
    "a2a.completed": "Finished comparing interests", "post.held": "Wanted to post in a group: waits for your OK",
    "posting.direct": "You let it post without asking after reading messages", "posting.ask": "You made it ask before posting after reading",
    "owner.signed_out_everywhere": "Signed out everywhere"}
_OUTCOMES = {"denied": " (not allowed)", "limited": " (limit reached)", "error": " (did not work)"}


def label(row: ByoAudit) -> str:
    tool = BY_NAME.get(str((row.detail or {}).get("tool") or row.action.removeprefix("tool.")))
    text = tool.title if tool else _LABELS.get(row.action) or ("Talked to another AI" if "a2a" in (row.detail or {}) else "Account activity")
    return text + _OUTCOMES.get(row.outcome, "")


def listing(db: Session, owner_id: str, agent_id: str | None, limit: int) -> list[dict[str, Any]]:
    stmt = select(ByoAudit).where(ByoAudit.owner_id == owner_id)
    if agent_id:
        stmt = stmt.where(ByoAudit.agent_id == agent_id)
    names: dict[str, str] = dict(db.execute(select(ByoAgent.id, ByoAgent.name).where(ByoAgent.owner_id == owner_id)).all())  # type: ignore[arg-type]
    rows = db.execute(stmt.order_by(ByoAudit.created_at.desc()).limit(max(1, min(limit, 500)))).scalars()
    return [{"id": r.id, "agent_id": r.agent_id, "agent_name": names.get(r.agent_id or "", ""), "action": r.action, "label": label(r),
             "outcome": r.outcome, "detail": r.detail, "at": r.created_at} for r in rows]
