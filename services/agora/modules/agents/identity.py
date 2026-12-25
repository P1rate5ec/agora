"""An agent's identity: its own `users` row and its own chat account.

The chat account is made when the agent is made. If the chat engine is down at that moment the agent still exists, the
side effect ACCOUNT keeps trying, and until then its messages go out through Agora with its name in the text. The
account's key is stored sealed (core.crypto) and handed to the bridge before each post (`speak_as`), so an agent posts
under its own account after a restart and from every process.
"""
from __future__ import annotations

import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.bridge import get_chat_bridge
from agora.core.crypto import open_secret, seal_secret
from agora.core.models import Group, GroupMember, User

from .models import Agent

log = logging.getLogger("agora.agents")
ACCOUNT = "agents.create_chat_account"
CLOSE = "agents.close_chat_account"


def create_agent(db: Session, kind: str, name: str, owner_user_id: str | None = None, group_id: str | None = None) -> Agent:
    from . import runtime as rt

    name = re.sub(r"\s+", " ", name).strip()[:80] or "AI agent"
    user = User(display_name=f"{name} (AI)", is_agent=True, owner_user_id=owner_user_id, status="active")
    db.add(user)
    db.flush()
    agent = Agent(user_id=user.id, owner_user_id=owner_user_id, kind=kind, group_id=group_id, name=name, bot_email="",
                  api_key_enc="")
    db.add(agent)
    db.flush()
    try:
        make_chat_account(db, agent)
    except Exception as exc:  # noqa: BLE001 - the chat engine is down or refused: keep the agent, try again later
        log.warning("chat account for an agent could not be made yet (%s)", type(exc).__name__)
        sideeffects.enqueue(db, ACCOUNT, {"agent_id": agent.id}, key=f"{ACCOUNT}:{agent.id}")
    rt.audit(db, agent, "agent.created", detail={"kind": kind})
    return agent


def make_chat_account(db: Session, agent: Agent) -> None:
    """Create the agent's chat account and store its key. Safe to call again: it does nothing once there is one."""
    user = db.get(User, agent.user_id)
    if user is None or user.status != "active" or user.zulip_user_id:
        return
    owner = db.get(User, agent.owner_user_id) if agent.owner_user_id else None
    short = re.sub(r"[^a-z0-9]+", "-", agent.name.lower()).strip("-")[:30] or "agent"
    bot = get_chat_bridge().create_bot(owner.zulip_user_id if owner else None, f"{agent.name} (AI)", f"{short}-{user.id[-6:]}")
    if not bot.get("user_id"):
        raise RuntimeError("the chat engine returned no account")
    user.zulip_user_id = str(bot["user_id"])
    agent.bot_email = str(bot.get("email") or "")
    agent.api_key_enc = seal_secret(bot["api_key"]) if bot.get("api_key") else ""
    db.flush()


@sideeffects.handler(ACCOUNT)
def _retry_account(db: Session, payload: dict) -> None:
    agent = db.get(Agent, payload.get("agent_id") or "")
    if agent is None or not agent.enabled:
        return
    make_chat_account(db, agent)
    user = db.get(User, agent.user_id)
    if user is None or not user.zulip_user_id:
        return
    # It joined these groups while it had no chat account: put it in their channels now.
    channels = db.execute(select(Group.zulip_channel_id).join(GroupMember, GroupMember.group_id == Group.id)
                          .where(GroupMember.user_id == user.id, GroupMember.left_at.is_(None),
                                 Group.zulip_channel_id.is_not(None))).scalars().all()
    for channel in channels:
        get_chat_bridge().add_channel_members(channel, [user.zulip_user_id])


def agent_user(db: Session, agent: Agent) -> User | None:
    return db.get(User, agent.user_id)


def speak_as(db: Session, agent: Agent) -> str | None:
    """The `as_bot` value for this agent's posts, with its key registered at the bridge. None: no chat account yet."""
    if not agent.bot_email:
        return None
    register = getattr(get_chat_bridge(), "register_bot_key", None)
    if register is not None and agent.api_key_enc:
        user = db.get(User, agent.user_id)
        try:
            register(str(user.zulip_user_id or "") if user else "", agent.bot_email, open_secret(agent.api_key_enc) or "")
        except Exception as exc:  # noqa: BLE001 - an unreadable key (rotated secret): the bridge names the agent instead
            log.warning("an agent's chat key could not be read (%s)", type(exc).__name__)
    return agent.bot_email


def retire(db: Session, agent: Agent) -> None:
    """Stop an agent for good: it leaves its groups and its chat account is closed (retried if the engine is down)."""
    from agora.core import groups as core_groups

    agent.enabled = False
    user = db.get(User, agent.user_id)
    if user is None:
        return
    for gid in db.execute(select(GroupMember.group_id).where(GroupMember.user_id == user.id,
                                                             GroupMember.left_at.is_(None))).scalars().all():
        core_groups.remove_member(db, gid, user.id)
    user.status = "deleted"
    if user.zulip_user_id:
        try:
            get_chat_bridge().deactivate_user(user.zulip_user_id)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not close an agent's chat account yet (%s)", type(exc).__name__)
            sideeffects.enqueue(db, CLOSE, {"zulip_user_id": user.zulip_user_id}, key=f"{CLOSE}:{agent.id}")
    agent.api_key_enc = ""
    db.flush()


@sideeffects.handler(CLOSE)
def _close_account(db: Session, payload: dict) -> None:
    get_chat_bridge().deactivate_user(payload["zulip_user_id"])
