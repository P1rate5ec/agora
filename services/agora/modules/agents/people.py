"""Which people's AI agents a member can choose from, by name: people they are connected to or share a group with, who
turned AI on, have a personal agent and allow this use. Never a directory of who uses AI."""
from __future__ import annotations

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import Group, GroupMember

from .models import Agent, AgentSettings

Use = Literal["rooms", "prescreen"]


def _known_to(db: Session, user_id: str) -> set[str]:
    from agora.modules.requests import api as requests_api

    mine = select(GroupMember.group_id).join(Group, Group.id == GroupMember.group_id).where(
        GroupMember.user_id == user_id, GroupMember.left_at.is_(None), Group.status == "open")
    shared = db.execute(select(GroupMember.user_id).where(GroupMember.group_id.in_(mine), GroupMember.left_at.is_(None))).scalars()
    return (set(shared) | set(requests_api.connections_of(db, user_id))) - {user_id}


def candidates(db: Session, viewer_id: str, use: Use, q: str = "", limit: int = 50) -> list[dict]:
    """[{user_id, name, agent_name}] by name."""
    from agora.modules.moderation import api as moderation_api
    from agora.modules.profile import api as profile_api

    known = _known_to(db, viewer_id)
    if not known:
        return []
    allow = AgentSettings.allow_rooms if use == "rooms" else AgentSettings.allow_prescreen
    rows = db.execute(select(Agent.owner_user_id, Agent.name).join(AgentSettings, AgentSettings.user_id == Agent.owner_user_id)
                      .where(Agent.kind == "personal", Agent.enabled.is_(True), Agent.owner_user_id.in_(known),
                             AgentSettings.ai_opt_in.is_(True), allow.is_(True))).all()
    names = profile_api.visible_names(db, [r[0] for r in rows], viewer_id)
    needle = " ".join(q.lower().split())
    out = [{"user_id": uid, "name": names[uid], "agent_name": agent_name} for uid, agent_name in rows
           if uid in names and needle in names[uid].lower() and moderation_api.may_reach(db, viewer_id, uid)]
    return sorted(out, key=lambda r: r["name"].lower())[:limit]
