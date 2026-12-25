"""An AI that has just read what other people wrote does not post on its own (the "rule of two").

Text by other members can carry instructions meant for the AI that reads it. An AI that reads such text AND may post
without asking could be made to speak for its owner. So for an hour after a tool gave it text written by others,
`post_group_message` puts the message up for the owner's approval instead of posting it. The server decides; nothing the
AI says changes it. The owner can switch this off for one AI, after reading the warning (`DIRECT_WARNING`)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest
from agora.core.ids import utcnow

from . import service
from .models import ByoAgent
from .plans import limits_for
from .service import AgentPrincipal
from .toolspec import ToolError

ASK_WINDOW = timedelta(hours=1)
NAMES_ONLY = frozenset({"list_my_groups", "list_connections"})  # names an AI needs to pick a group or person, nothing longer
HELD = "post.held"
NOTE = ("Not posted: you read text written by other members in the last hour, so your owner reviews this message in Agora first. "
        "They can change it, and it goes out only if they approve.")
DIRECT_WARNING = ("If this AI posts without asking after reading other people's messages, a message someone else wrote could trick it "
                  "into posting something you did not want, or into revealing something from another group.")


def _mentions_others(value: Any) -> bool:
    """Is there any marked text by other people (untrusted.untrusted) in this answer?"""
    if isinstance(value, dict):
        return any(_mentions_others(v) for v in value.values())
    if isinstance(value, list | tuple):
        return any(_mentions_others(v) for v in value)
    return isinstance(value, str) and "<untrusted source=" in value


def note_read(db: Session, agent_id: str) -> None:
    db.execute(update(ByoAgent).where(ByoAgent.id == agent_id).values(read_members_at=utcnow()).execution_options(synchronize_session="fetch"))


def after_tool(db: Session, agent_id: str, tool: str, out: dict[str, Any]) -> None:
    """Called for every successful tool call, before its answer leaves (the route commits first)."""
    if tool not in NAMES_ONLY and _mentions_others(out):
        note_read(db, agent_id)


def must_ask(db: Session, agent_id: str, now: datetime | None = None) -> bool:
    agent = db.get(ByoAgent, agent_id, populate_existing=True)
    if agent is None:
        return True
    read = service._aware(agent.read_members_at)
    return not agent.post_after_reading and read is not None and read > (now or utcnow()) - ASK_WINDOW


def hold(db: Session, p: AgentPrincipal, group_id: str, message: str, topic: str) -> dict[str, Any]:
    """The message as a draft for the owner. Counted like drafts, so an AI cannot flood its owner."""
    from . import drafts

    if service._count(db, utcnow() - timedelta(days=1), agent_id=p.agent_id, action=HELD) >= limits_for(db, p.owner_id)["drafts_per_day"]:
        raise ToolError("rate limit: too many drafts per day")
    out = drafts.waiting_post(db, p, group_id, message, topic)
    service.audit(db, p.agent_id, p.owner_id, HELD)
    return {"posted": False, "message_id": None, "labelled_as_ai": True, "approval_id": out["approval_id"], "status": "pending", "note": NOTE}


def mode(agent: ByoAgent) -> str:
    return "direct" if agent.post_after_reading else "ask"


def set_mode(db: Session, owner_id: str, agent_id: str, after_reading: str, understood: bool) -> ByoAgent:
    agent = service.get_owned(db, owner_id, agent_id)
    direct = after_reading == "direct"
    if direct and not understood:
        raise BadRequest(DIRECT_WARNING + " Confirm that you understand this first.")
    if agent.post_after_reading != direct:
        agent.post_after_reading = direct
        db.flush()
        service.audit(db, agent.id, owner_id, "posting.direct" if direct else "posting.ask")
    return agent
