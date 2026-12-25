"""Putting an agent's words into the chat: always labelled as AI, always from the agent's own account, content-checked,
and queued for another try when the chat engine does not answer."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core import sideeffects
from agora.core.bridge import get_chat_bridge
from agora.core.models import Group, User

from . import background
from . import runtime as rt
from .identity import agent_user, speak_as
from .models import Agent

log = logging.getLogger("agora.agents")
WITHHELD = "My reply was withheld by the content filter."


def deliver(db: Session, group: Group, agent: Agent, asker_id: str, topic: str | None, text: str) -> str:
    """Post per policy: "post" -> in the topic; "read" -> DM to the asker only.
    Returns "posted" | "dm" | "queued" (the chat did not answer; it is sent later) | "none"."""
    from agora.modules.moderation import api as moderation_api

    allowed, _reasons = moderation_api.check_text(text)
    if not allowed:
        rt.audit(db, agent, "assistant.withheld", actor_id=asker_id, group_id=group.id)
        text = WITHHELD
    payload = {"agent_id": agent.id, "group_id": group.id, "content": rt.labelled(agent, text)}
    if group.ai_policy == "post":
        payload |= {"topic": topic or "general"}
        done, action = "posted", "assistant.posted"
    elif group.ai_policy == "read":
        asker, bot = db.get(User, asker_id), agent_user(db, agent)
        if not (asker and asker.zulip_user_id and bot and bot.zulip_user_id):
            return "none"
        payload |= {"dm_to": asker_id}
        done, action = "dm", "assistant.dm"
    else:
        return "none"
    how = send(db, payload)
    rt.audit(db, agent, action, actor_id=asker_id, group_id=group.id)
    return done if how == "sent" else "queued"


def send(db: Session, payload: dict) -> str:
    """Send now, or queue it when the chat engine fails. "sent" | "queued"."""
    try:
        _send(db, payload)
        return "sent"
    except Exception as exc:  # noqa: BLE001 - engine down or refusing: the side-effect runner tries again
        log.warning("an AI message could not be sent yet (%s)", type(exc).__name__)
        sideeffects.enqueue(db, background.POST, payload)
        return "queued"


def _send(db: Session, p: dict) -> None:
    agent = db.get(Agent, p["agent_id"])
    group = db.get(Group, p["group_id"])
    if agent is None or group is None or not agent.enabled or group.status != "open" or group.ai_policy == "humans_only":
        return  # switched off meanwhile: say nothing
    as_bot = speak_as(db, agent)
    if not p.get("dm_to"):
        core_groups.post_to_group(db, group.id, p["content"], topic=p.get("topic") or "general", as_bot=as_bot)
        return
    asker, bot = db.get(User, p["dm_to"]), agent_user(db, agent)
    if asker and asker.zulip_user_id and bot and bot.zulip_user_id and core_groups.is_member(db, group.id, asker.id):
        chat = get_chat_bridge()
        cid = chat.open_dm([asker.zulip_user_id, bot.zulip_user_id], f"{rt.AI_LABEL} Private reply from {agent.name} (AI agent)")
        chat.send_dm(cid, p["content"], as_bot=as_bot)


@sideeffects.handler(background.POST, scrub=True)  # the payload carries the message text
def _post_later(db: Session, payload: dict) -> None:
    _send(db, payload)
