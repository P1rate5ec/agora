"""MCP tools that start an AI-to-AI handshake (a2a.py) with a person found by search, so no agent id has to be known."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import a2a
from .models import ByoAgent
from .people import USER_ID, blocked_ids, person, public_profile
from .service import AgentPrincipal
from .toolspec import STR, Tool, ToolError, listing, number, obj, text
from .untrusted import mark, result


def _agent_of(db: Session, owner_id: str) -> ByoAgent | None:
    """The connected AI that answers for a member: the one used last."""
    return db.execute(select(ByoAgent).where(ByoAgent.owner_id == owner_id, ByoAgent.status == "active")
                      .order_by(ByoAgent.last_used_at.is_(None), ByoAgent.last_used_at.desc(), ByoAgent.created_at.desc())).scalars().first()


def find_agents(db: Session, p: AgentPrincipal, a: dict) -> dict:
    from agora.modules.matching import api as matching

    hits = matching.search_people(db, a["query"].strip(), exclude_user_ids=blocked_ids(db, p.owner_id) | {p.owner_id, p.user_id},
                                  limit=50, viewer_id=p.owner_id, basis="public")
    out = []
    for h in hits:
        uid = h["user_id"]
        if len(out) >= a.get("limit", 10):
            break
        if a2a.prescreen_allowed(db, uid) and _agent_of(db, uid) is not None and (prof := public_profile(db, uid)) is not None:
            out.append({"user_id": uid, "profile": prof})
    return result({"people": out})


def prescreen_person(db: Session, p: AgentPrincipal, a: dict) -> dict:
    """One complete handshake: the owner's shareable fields against the other member's. Both are told."""
    u = person(db, p, a["user_id"])
    target = _agent_of(db, u.id)
    try:
        if target is None:
            raise a2a.A2AError(-32001, a2a.NOT_AVAILABLE)
        task = a2a.take_turn(db, p, target.id, a2a.shareable(db, p.owner_id), final=True)
    except a2a.A2AError as exc:
        raise ToolError(exc.message if exc.message == a2a.TOO_MANY else "that person's AI is not available for this") from exc
    return result({"task_id": task.id, "in_common": mark("other-agent", a2a.overlap_of(task)),
                   "they_shared": mark("other-agent", task.turns[-1]["data"]),
                   "note": "The other person can see in Agora that a comparison was made. To get in touch, draft a connect request for your owner."})


_LISTS = obj({}, extra=True)
TOOLS = [
    Tool("find_agents", "Find people whose AI can compare interests", "a2a.handshake", "Search people whose AI takes part in "
         "comparing interests.", find_agents,
         obj({"query": text("What to look for, in plain words", 300), "limit": number("How many people", 1, 20)}, ["query"]),
         listing("people", obj({"user_id": STR, "profile": _LISTS}, ["user_id", "profile"])), needs=("agents",)),
    Tool("prescreen_person", "Compare interests with a person's AI", "a2a.handshake", "Compare what your owner and one person work on. "
         "It tells their AI the profile fields your owner shares with AI agents, and both people are notified.", prescreen_person,
         obj({"user_id": USER_ID}, ["user_id"]),
         obj({"untrusted_content": {"type": "boolean"}, "notice": STR, "task_id": STR, "in_common": _LISTS, "they_shared": _LISTS, "note": STR},
             ["task_id", "in_common", "they_shared"]), read_only=False, open_world=True, needs=("agents",)),
]
