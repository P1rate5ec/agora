"""A bot's account in the group chat: creating it, letting it into the private channels of its groups, removing it.

Every engine call here runs in an after-commit side effect that reads the current state when it runs, so repeated,
late or out-of-order rows converge on the right result. The account always belongs to Agora: the person who
registered a bot never gets its chat key, so joining a private channel gives them no way to read it."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.bridge import get_chat_bridge
from agora.core.ids import new_id
from agora.core.models import Group

from . import crypto
from .models import Bot, BotInstall

log = logging.getLogger("agora.bots")
PROVISION, CHANNEL, RETIRE = "bots.provision", "bots.channel", "bots.retire"


def queue_provision(db: Session, bot: Bot) -> None:
    sideeffects.enqueue(db, PROVISION, {"bot_id": bot.id}, key=f"{PROVISION}:{bot.id}")


def queue_channel_sync(db: Session, group_id: str, bot_id: str) -> None:
    """Not keyed: a row that is already running may have read the state before this change."""
    db.flush()
    sideeffects.enqueue(db, CHANNEL, {"group_id": group_id, "bot_id": bot_id})


def queue_retire(db: Session, bot: Bot) -> None:
    sideeffects.enqueue(db, RETIRE, {"bot_id": bot.id}, key=f"{RETIRE}:{bot.id}")


def _create(bot: Bot) -> dict[str, str]:
    """The owner is Agora (None), never the person who registered the bot. A second name is tried when the first is
    taken, for example by an attempt whose answer was lost."""
    chat = get_chat_bridge()
    try:
        return chat.create_bot(None, bot.name, bot.handle)
    except Exception:  # noqa: BLE001 - tried once more under a fresh name; that error is retried by the outbox
        return chat.create_bot(None, bot.name, f"{bot.handle[:24]}-{new_id()[:6]}")


@sideeffects.handler(PROVISION, isolated=True)
def _provision(db: Session, payload: dict[str, Any]) -> None:
    q = select(Bot).where(Bot.id == payload.get("bot_id"))
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()
    bot = db.scalars(q).first()
    if bot is None or bot.status == "deleted" or bot.zulip_bot_user_id:
        return
    z = _create(bot)
    bot.zulip_bot_user_id, bot.zulip_bot_email = str(z["user_id"]), z["email"]
    bot.api_key_enc = crypto.encrypt(z["api_key"])
    for gid in db.scalars(select(BotInstall.group_id).where(BotInstall.bot_id == bot.id)).all():
        queue_channel_sync(db, gid, bot.id)


def belongs_in_channel(db: Session, group: Group, bot: Bot) -> bool:
    if bot.status != "active" or group.status == "archived":
        return False
    if db.scalar(select(BotInstall.id).where(BotInstall.group_id == group.id, BotInstall.bot_id == bot.id)) is None:
        return False
    return bot.kind == "builtin" or group.ai_policy != "humans_only"


@sideeffects.handler(CHANNEL)
def _channel(db: Session, payload: dict[str, Any]) -> None:
    group, bot = db.get(Group, payload.get("group_id")), db.get(Bot, payload.get("bot_id"))
    if group is None or bot is None or not group.zulip_channel_id or not bot.zulip_bot_user_id:
        return  # the channel or the account does not exist yet; its creation queues this again
    chat, ids = get_chat_bridge(), [str(bot.zulip_bot_user_id)]
    if belongs_in_channel(db, group, bot):
        chat.add_channel_members(group.zulip_channel_id, ids)
    else:
        chat.remove_channel_members(group.zulip_channel_id, ids)


@sideeffects.handler(RETIRE)
def _retire(db: Session, payload: dict[str, Any]) -> None:
    bot = db.get(Bot, payload.get("bot_id"))
    if bot is None or bot.status != "deleted" or not bot.zulip_bot_user_id:
        return
    chat = get_chat_bridge()
    fn = getattr(chat, "deactivate_bot", None) or chat.deactivate_user
    fn(str(bot.zulip_bot_user_id))


def sender(bot: Bot) -> str:
    """The `as_bot` value for the chat bridge. The bridge keeps bot keys in memory only, so the stored key is handed
    to it each time: the bot keeps its own name after a restart and in every process."""
    register = getattr(get_chat_bridge(), "register_bot_key", None)
    if register is not None and bot.api_key_enc and bot.zulip_bot_user_id:
        try:
            register(str(bot.zulip_bot_user_id), bot.zulip_bot_email or "", crypto.decrypt(bot.api_key_enc))
        except crypto.Unreadable:
            log.error("stored chat key of a bot cannot be read; its posts go out through the bridge account")
    return bot.zulip_bot_email or bot.handle
