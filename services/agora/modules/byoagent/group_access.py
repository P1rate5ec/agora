"""The owner's picker: every group they are in, what its AI setting allows, and what one agent may do there."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.errors import BadRequest
from agora.core.ids import utcnow

from . import grants, service
from .models import AgentGroupGrant, ByoToken, OAuthGrant

NEEDS = {"read": "groups.read", "draft": "drafts.write", "post": "groups.post"}  # grant -> permission of the connection
NOTES = {"humans_only": "This group is for people only. A group admin can change that in the group's AI setting.",
         "read": "AI can read and draft here, not post."}


def _permissions(db: Session, agent_id: str) -> set[str]:
    """Everything the agent's live connection or access keys allow."""
    out: set[str] = set()
    for scopes in db.execute(select(OAuthGrant.scopes).where(OAuthGrant.agent_id == agent_id, OAuthGrant.revoked_at.is_(None))).scalars():
        out |= set(scopes or [])
    for scopes in db.execute(select(ByoToken.scopes).where(ByoToken.agent_id == agent_id, ByoToken.revoked_at.is_(None), ByoToken.expires_at > utcnow(),
                                                           ByoToken.oauth_grant_id.is_(None))).scalars():
        out |= set(scopes or [])
    return out


def _allowed(policy: str) -> list[str]:
    return [s for s in ("read", "draft", "post") if policy in grants.POLICY_ALLOWS[s]]


def listing(db: Session, owner_id: str, agent_id: str) -> dict[str, Any]:
    service.get_owned(db, owner_id, agent_id)
    active = {g.group_id: g for g in db.execute(select(AgentGroupGrant).where(
        AgentGroupGrant.agent_id == agent_id, AgentGroupGrant.owner_id == owner_id, AgentGroupGrant.revoked_at.is_(None))).scalars()}
    have, out = _permissions(db, agent_id), []
    for group in sorted((g for g in core_groups.groups_of(db, owner_id) if g.status == "open"), key=lambda g: (g.name.lower(), g.id)):
        g = active.get(group.id)
        granted = [s for s in ("read", "draft", "post") if g is not None and s in (g.scopes or [])]
        needs = {NEEDS[s] for s in granted} | ({"groups.read"} if granted else set())
        out.append({"group_id": group.id, "name": group.name, "ai_policy": group.ai_policy, "allowed": _allowed(group.ai_policy), "granted": granted,
                    "grant_id": g.id if g else None, "needs_permission": sorted(needs - have), "note": NOTES.get(group.ai_policy, "")})
    return {"agent_id": agent_id, "groups": out}


def replace(db: Session, owner_id: str, agent_id: str, wanted: list[tuple[str, list[str]]]) -> dict[str, Any]:
    """Set the whole list at once. The caller's transaction makes it all or nothing. Unchanged groups are left alone,
    so their admins hear nothing."""
    service.get_owned(db, owner_id, agent_id)
    now = {row["group_id"]: row for row in listing(db, owner_id, agent_id)["groups"]}
    target = {gid: sorted(set(scopes)) for gid, scopes in wanted}
    if len(target) != len(wanted):
        raise BadRequest("the same group is listed twice")
    for gid, scopes in target.items():
        row = now.get(gid)
        if row is None:
            raise BadRequest("you are not in one of these groups any more; reload and try again")
        if any(s not in grants.GRANT_SCOPES for s in scopes):
            raise BadRequest("a group can be given: read, draft, post")
        if refused := [s for s in scopes if s not in row["allowed"]]:
            raise BadRequest(f"{row['name']} does not allow AI to {' or '.join(refused)}")
    for g in grants.list_for_agent(db, owner_id, agent_id):
        if not target.get(g.group_id):
            grants.owner_revoke(db, owner_id, g.id)
    for gid, scopes in target.items():
        if scopes and scopes != sorted(now[gid]["granted"]):
            grants.create_grant(db, owner_id, agent_id, gid, scopes)
    return listing(db, owner_id, agent_id)
