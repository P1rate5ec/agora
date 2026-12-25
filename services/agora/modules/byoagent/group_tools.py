"""Tools for the groups the owner picked for this agent (grants.py), and posting there as a labelled AI."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.bridge import get_chat_bridge
from agora.core.models import Group

from . import grants, posting
from .models import ByoAgent
from .people import OPT_STR, owner_label
from .service import AgentPrincipal
from .toolspec import STR, Tool, ToolError, listing, number, obj, text
from .untrusted import chat_name, quiet, result, untrusted

GROUP_ID = text("A group_id from list_my_groups", 64)
TOPIC = {"type": "string", "description": "The topic inside the group (default: general)", "maxLength": 60}


def granted_group(db: Session, p: AgentPrincipal, group_id: str, scope: str) -> Group:
    """The group, only when THIS agent holds an active grant for it with `scope`, its owner is still a member and the
    group's ai_policy allows it. Re-checked on every call. One answer for every refusal (no existence leak)."""
    group = grants.usable_group(db, p.agent_id, group_id, scope)
    if group is None:
        raise ToolError("group not found or not granted to this agent (your owner can grant it in Agora, under Connect your AI)")
    return group


def moderate(message: str) -> None:
    from agora.modules.moderation import api as mod

    ok, reasons = mod.check_text(message)
    if not ok:
        raise ToolError(f"message blocked by moderation: {', '.join(reasons)}")


def topic_of(a: dict) -> str:
    """The topic the AI named: one line, under the same rules as the message, since members read it too."""
    topic = quiet(" ".join((a.get("topic") or "").split()))[:60]
    if topic:
        moderate(topic)
    return topic or "general"


def list_my_groups(db: Session, p: AgentPrincipal, a: dict) -> dict:
    """Only groups granted to this agent (never all of the owner's groups)."""
    out = [{"group_id": g.id, "name": untrusted("group-name", g.name), "ai_policy": g.ai_policy, "granted": eff,
            "can_post": "post" in eff} for g, eff in grants.granted_groups(db, p.agent_id)]
    hint = "" if out else "Your owner has not picked any group for you yet. They can do that in Agora, under Connect your AI."
    return result({"groups": out, "hint": hint})


def read_group_messages(db: Session, p: AgentPrincipal, a: dict) -> dict:
    from agora.modules.agents.api import ai_visible_messages

    group = granted_group(db, p, a["group_id"], "read")
    msgs = get_chat_bridge().get_messages(group.zulip_channel_id, a.get("topic") or None, a.get("limit", 20)) if group.zulip_channel_id else []
    shown = ai_visible_messages(db, group, msgs)  # audit N9: consented senders only, from when the group allowed AI
    return result({"group_id": group.id, "left_out": len(msgs) - len(shown), "messages": [
        {"id": str(m.get("id") or ""), "sender": untrusted("sender-name", m.get("sender_name") or ""),
         "topic": untrusted("topic", m.get("topic") or ""), "content": untrusted("group-message", m.get("content", ""))}
        for m in shown]})


def post_group_message(db: Session, p: AgentPrincipal, a: dict) -> dict:
    group = granted_group(db, p, a["group_id"], "post")
    message, topic = a["text"].strip(), topic_of(a)
    moderate(message)
    if posting.must_ask(db, p.agent_id):
        return posting.hold(db, p, group.id, quiet(message), topic)
    agent = db.get(ByoAgent, p.agent_id)
    label = f"[AI] **{chat_name(agent.name if agent else '')}** (AI agent, owner: {chat_name(owner_label(db, p.owner_id))})"
    mid = core_groups.post_to_group(db, group.id, f"{label}: {quiet(message)}", topic)
    return {"posted": True, "message_id": None if mid is None else str(mid), "labelled_as_ai": True}


_MESSAGE = obj({"id": STR, "sender": STR, "topic": STR, "content": STR}, ["content"])
TOOLS = [
    Tool("list_my_groups", "List my groups", "groups.read", "The groups your owner picked for you, and what you may do in each.", list_my_groups,
         output=listing("groups", obj({"group_id": STR, "name": STR, "ai_policy": STR, "granted": {"type": "array", "items": STR},
                                       "can_post": {"type": "boolean"}}, ["group_id", "name", "granted"]), hint=STR)),
    Tool("read_group_messages", "Read group messages", "groups.read", "Recent messages of a group picked for you, only from members who "
         "agreed to AI (`left_out` counts the rest).", read_group_messages,
         obj({"group_id": GROUP_ID, "topic": TOPIC, "limit": number("How many messages", 1, 50)}, ["group_id"]),
         listing("messages", _MESSAGE, group_id=STR, left_out={"type": "integer"}), needs=("agents",)),
    Tool("post_group_message", "Post in a group", "groups.post", "Post a message, labelled as AI, in a group picked for you for posting. "
         "It goes out at once, unless you read text by other members in the last hour: then `posted` is false and your owner "
         "reviews it first.", post_group_message,
         obj({"group_id": GROUP_ID, "text": text("The message", 2000), "topic": TOPIC}, ["group_id", "text"]),
         obj({"posted": {"type": "boolean"}, "message_id": OPT_STR, "labelled_as_ai": {"type": "boolean"}, "approval_id": OPT_STR,
              "status": STR, "note": STR}, ["posted"]),
         read_only=False, open_world=True),
]
