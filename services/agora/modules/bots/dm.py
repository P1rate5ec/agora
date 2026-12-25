"""Direct messages between a member and a bot.

The chat engine's realm lets only administrators start a direct message, and every DM must include one
(`bridge/realm_policy.py`), so members cannot open a DM with a bot in the chat engine itself. Instead a member asks
Agora (`POST /v1/bots/{bot_id}/dm`): Agora checks that the member may use the bot and opens, through the bridge bot,
a conversation with exactly the member, the bot and the bridge bot. Opening it again returns the same conversation.
Inbound `chat.message` events in that conversation are routed to the bot as a DM (`dispatch.dispatch_dm`).
Bots are never added to the engine's DM groups: a member could then start a group DM with a bot plus another
member and go around connect requests.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core.bridge import get_chat_bridge
from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.models import Group, User

from .access import can_use
from .models import Bot, BotDm, BotInstall


def _intro(bot: Bot) -> str:
    if bot.kind == "third_party":
        return (f"Direct messages with {bot.name}, a third-party bot (not run by Agora). What you write here is sent "
                f"to the bot owner's server. Write a message or a command such as /help.")
    return f"Direct messages with {bot.name} (Agora built-in bot)."


def view(db: Session, row: BotDm, bot: Bot, created: bool) -> dict[str, Any]:
    from .views import bot_view

    return {"conversation_id": row.conversation_id, "bot": bot_view(bot), "created": created}


def ensure(db: Session, user: User, bot: Bot) -> tuple[BotDm, bool]:
    """The member's conversation with the bot, opened if there is none yet: (row, created)."""
    q = select(BotDm).where(BotDm.bot_id == bot.id, BotDm.user_id == user.id)
    row = db.execute(q).scalar_one_or_none()
    if row is not None:
        return row, False
    if not user.zulip_user_id or not bot.zulip_bot_user_id:
        raise Conflict("the chat account is not ready yet; try again in a minute")
    # Real engine: the id is "dm:<sorted participant ids>", so a retry after a lost commit reopens the same one.
    cid = get_chat_bridge().open_dm([str(user.zulip_user_id), str(bot.zulip_bot_user_id)], _intro(bot))
    row = BotDm(bot_id=bot.id, user_id=user.id, conversation_id=cid)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:  # a parallel request stored it first
        return db.execute(q).scalar_one(), False
    return row, True


def open_bot_dm(db: Session, user_id: str, bot_id: str) -> dict[str, Any]:
    """Open (or return) the member's DM with a bot. Idempotent per (member, bot)."""
    user = db.get(User, user_id)
    if user is None or user.is_agent:
        raise Forbidden("only members can message bots directly")
    bot = db.get(Bot, bot_id)
    if bot is None or not can_use(db, user_id, bot):
        raise NotFound("bot not found")
    row, created = ensure(db, user, bot)
    return view(db, row, bot, created)


def my_bot_dms(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(BotDm, Bot).join(Bot, Bot.id == BotDm.bot_id).where(BotDm.user_id == user_id)).all()
    return [view(db, r, b, created=False) for r, b in rows if can_use(db, user_id, b)]


def builtin_help(db: Session, bot: Bot, user_id: str) -> str:
    """What a built-in bot answers in a direct message when the message is not a command that works there."""
    cmds = ", ".join(f"/{c}" for c in (bot.commands or [])) or "its commands"
    gids = db.execute(select(BotInstall.group_id).where(BotInstall.bot_id == bot.id)).scalars().all()
    names = [g.name for gid in gids if core.is_member(db, gid, user_id) and (g := db.get(Group, gid)) is not None][:5]
    where = f" It is installed in: {', '.join(names)}." if names else " Ask a group admin to add it to your group."
    return f"{bot.name} works inside group chats: use {cmds} in a group's chat.{where}"
