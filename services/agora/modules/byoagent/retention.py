"""How long byoagent keeps things, and erasing a member.

| What | Kept |
| sign-in requests | 1 day after they lapse; 7 days once used (reuse of a code is still recognised) |
| used client-assertion ids | until the assertion itself expires |
| access tokens and refresh tokens | 30 days after they expire or are withdrawn |
| apps that registered but were never connected | 7 days (30 for apps identified by their own published document) |
| activity log | AGORA_BYOAGENT_AUDIT_DAYS, default 90, at least 31 |
| AI-to-AI handshakes | 90 days; one left open is closed after 7 |
| removed agents and withdrawn group access | 90 days |"""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User

from . import oauth_grants
from .models import (
    A2ATask,
    AgentGroupGrant,
    ByoAgent,
    ByoAudit,
    ByoToken,
    OAuthAssertion,
    OAuthClient,
    OAuthGrant,
    OAuthRefresh,
    OAuthRequest,
)

ERASED_NAME = "Deleted AI agent"


def audit_days() -> int:
    try:
        return max(31, int(os.environ.get("AGORA_BYOAGENT_AUDIT_DAYS", "90")))
    except ValueError:
        return 90


def _drop(db: Session, model: Any, *where: Any) -> int:
    return int(db.execute(delete(model).where(*where).execution_options(synchronize_session=False)).rowcount or 0)


def _dead(model: Any, before: datetime) -> Any:
    return or_(model.expires_at < before, and_(model.revoked_at.is_not(None), model.revoked_at < before))


def purge_expired(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily job. Returns how many rows of each kind went."""
    now = now or utcnow()

    def ago(days: int) -> datetime:
        return now - timedelta(days=days)

    db.flush()
    out: dict[str, int] = {"idle_apps": sum(oauth_grants.retire_idle(db, o) for o in db.execute(
        select(OAuthGrant.owner_id).where(OAuthGrant.revoked_at.is_(None), OAuthGrant.updated_at < ago(1)).distinct()).scalars().all())}
    out["requests"] = _drop(db, OAuthRequest, or_(and_(OAuthRequest.status != "used", OAuthRequest.expires_at < ago(1)),
                                                  OAuthRequest.expires_at < ago(7)))
    out["assertions"] = _drop(db, OAuthAssertion, OAuthAssertion.expires_at < now - timedelta(minutes=10))
    out["refresh_tokens"] = _drop(db, OAuthRefresh, _dead(OAuthRefresh, ago(30)))
    out["tokens"] = _drop(db, ByoToken, _dead(ByoToken, ago(30)))
    out["audit"] = _drop(db, ByoAudit, ByoAudit.created_at < ago(audit_days()))
    db.execute(update(A2ATask).where(A2ATask.state == "working", A2ATask.updated_at < ago(7)).values(state="canceled", updated_at=A2ATask.updated_at)
               .execution_options(synchronize_session=False))
    out["handshakes"] = _drop(db, A2ATask, A2ATask.updated_at < ago(90))
    out["group_grants"] = _drop(db, AgentGroupGrant, AgentGroupGrant.revoked_at < ago(90))
    out["grants"] = _drop(db, OAuthGrant, OAuthGrant.revoked_at < ago(90))
    out["agents"] = _drop(db, ByoAgent, ByoAgent.status == "revoked", ByoAgent.revoked_at < ago(90))
    used = or_(OAuthClient.client_id.in_(select(OAuthGrant.client_id)), OAuthClient.client_id.in_(select(OAuthRequest.client_id)))
    out["clients"] = _drop(db, OAuthClient, ~used, or_(and_(OAuthClient.kind != "cimd", OAuthClient.created_at < ago(7)), OAuthClient.created_at < ago(30)))
    db.flush()
    db.expire_all()
    return out


def erase_owner(db: Session, owner_id: str) -> None:
    """The account is gone: sign-ins, tokens, activity, handshakes and group access go; each agent identity stays as a
    nameless, revoked row so the messages it posted still show that an AI wrote them."""
    agents = db.execute(select(ByoAgent).where(ByoAgent.owner_id == owner_id)).scalars().all()
    ids = [a.id for a in agents]
    for model in (OAuthRefresh, OAuthRequest, OAuthGrant, ByoToken, ByoAudit, AgentGroupGrant):
        _drop(db, model, model.owner_id == owner_id)
    if ids:
        _drop(db, A2ATask, or_(A2ATask.initiator_agent_id.in_(ids), A2ATask.target_agent_id.in_(ids)))
        _drop(db, ByoAudit, ByoAudit.agent_id.in_(ids))
    for a in agents:
        a.name, a.description = ERASED_NAME, ""
        if (u := db.get(User, a.user_id)) is not None:
            u.display_name = ERASED_NAME
    db.flush()
    for row in list(db.identity_map.values()):  # only this module's rows: other modules may be mid-erasure
        if type(row).__module__.startswith("agora.modules.byoagent."):
            db.expire(row)
