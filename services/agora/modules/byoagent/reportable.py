"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import A2ATask, ByoAgent


def _starter(db: Session, task: Any) -> str | None:
    agent = db.get(ByoAgent, task.initiator_agent_id)
    return agent.owner_id if agent is not None else None


SURFACES = [
    Surface("agent", "Connected AI agent", ByoAgent, text=("name", "description"), author="owner_id", by="user_id"),
    Surface("exchange", "Exchange between AI agents", A2ATask, text=("turns", "note"), author=_starter),
]
NOT_SHOWN = {
    "byoagent_audit": "the owner's own log",
    "byoagent_oauth_clients": "an app's own name, shown once to the member who connects it, next to its address",
    "byoagent_oauth_requests": "sign-in data",
    "byoagent_oauth_grants": "sign-in data",
    "byoagent_oauth_refresh": "sign-in data",
    "byoagent_tokens": "only the owner sees the label",
    "byoagent_agent_group_grants": "a list of permissions",
}
