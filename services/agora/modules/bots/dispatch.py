"""Routing `chat.message` events to bots: who is addressed, may it get the message, and what it is given.

Runs inside the transaction that records the message, so nothing here calls a network: third-party bots get a
`deliveries` row, answers go through the `posting` outbox, and built-in commands that search the web or the matching
index run in the side effect `bots.run_command` after the commit."""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.core.models import Group, User

from . import access, crypto, deliveries, dm, posting
from .builtin import BUILTINS, by_command
from .builtin.base import Ctx, Private
from .mentions import addressed_bot
from .models import Bot, BotDm, BotInstall

log = logging.getLogger("agora.bots")
RUN = "bots.run_command"
COMMANDS_PER_MINUTE = 20  # built-in commands per member and group
TEXT_MAX = 4000
_CMD = re.compile(r"^/([a-z0-9_-]{1,32})(?:\s+(.*))?$", re.IGNORECASE | re.DOTALL)


def installs_in(db: Session, group_id: str) -> list[tuple[BotInstall, Bot]]:
    """Active bots in the group, oldest first (the first one keeps a command two bots share)."""
    rows = db.execute(select(BotInstall, Bot).join(Bot, Bot.id == BotInstall.bot_id)
                      .where(BotInstall.group_id == group_id, Bot.status == "active")
                      .order_by(BotInstall.created_at, BotInstall.id)).all()
    return [(i, b) for i, b in rows]


def _group_of(db: Session, payload: dict[str, Any]) -> Group | None:
    if payload.get("group_id"):
        return db.get(Group, payload["group_id"])
    if payload.get("channel_id"):
        return db.scalars(select(Group).where(Group.zulip_channel_id == str(payload["channel_id"]))).first()
    return None


def _body(bot: Bot, sender: User, payload: dict[str, Any], text: str, command: str | None, args: str,
          group: Group | None, now: datetime) -> dict[str, Any]:
    """The request body (docs/bots.md). The sender is a name and an id that only this bot knows."""
    d: dict[str, Any] = {
        "bot": {"id": bot.id, "handle": bot.handle},
        "group": {"id": group.id, "name": group.name, "ai_policy": group.ai_policy} if group is not None else None,
        "message": {"id": payload.get("message_id"), "topic": payload.get("topic") if group is not None else None,
                    "text": text[:TEXT_MAX],
                    "sender": {"id": deliveries.sender_ref(bot.id, sender.id), "display_name": sender.display_name}},
        "command": command, "args": args[:TEXT_MAX], "sent_at": now.isoformat()}
    if group is None:
        d["direct_message"] = True
    return d


def split_command(bot: Bot, text: str) -> tuple[str | None, str]:
    """("help", "me") for "/help me", and for "help me" when the bot declared that command; else (None, text)."""
    if (m := _CMD.match(text)):
        return m.group(1).lower(), (m.group(2) or "").strip()
    head, _, rest = text.partition(" ")
    return (head.lower(), rest.strip()) if head.lower() in (bot.commands or []) else (None, text)


def _to_third_party(db: Session, bot: Bot, trigger: str, sender: User, payload: dict[str, Any], command: str | None,
                    args: str, now: datetime, group: Group | None = None, row: BotDm | None = None) -> bool:
    scope = group.id if group is not None else f"dm:{row.id}"[:64] if row is not None else ""
    if group is not None and not access.allowed_in_group(db, bot, group):
        return False
    if access.agents_paused(db) or not deliveries.rate_ok(db, bot.id, scope, bot.rate_limit_per_min, now):
        return False
    body = _body(bot, sender, payload, payload.get("text") or "", command, args, group, now)
    mid = payload.get("message_id")
    return deliveries.queue(db, bot, trigger, body, sender=sender, group=group, dm=row,
                            source=str(mid) if mid else None) is not None


# ---- built-in bots ----------------------------------------------------------------------------------------------
def _member_scope(group_id: str, user_id: str) -> str:
    return "u:" + hashlib.sha256(f"{group_id}:{user_id}".encode()).hexdigest()[:40]


def _answer(db: Session, bot: Bot, group_id: str, topic: str, user_id: str, reply: Any) -> None:
    if isinstance(reply, Private):
        posting.queue_dm(db, bot, user_id, reply.text)
    elif reply:
        posting.queue_group_post(db, bot, group_id, topic, str(reply))


def run_builtin(db: Session, bot: Bot, group_id: str, sender_id: str, topic: str, command: str, args: str,
                now: datetime) -> None:
    """Run one command; its own writes are undone if it fails, and the member is told in plain words."""
    impl = BUILTINS[bot.builtin_key or ""]
    try:
        with db.begin_nested():
            q = select(BotInstall).where(BotInstall.group_id == group_id, BotInstall.bot_id == bot.id)
            if db.get_bind().dialect.name == "postgresql":  # two votes at once must not undo each other
                q = q.with_for_update().execution_options(populate_existing=True)
            inst = db.scalars(q).first()
            if inst is None:
                return
            reply = impl.handle_command(command, Ctx(db=db, group_id=group_id, user_id=sender_id, topic=topic,
                                                     args=args, install=inst, now=now))
            db.flush()
    except Exception as exc:  # noqa: BLE001 - a broken command must not lose the message or stay silent
        log.error("bot command %s failed (%s)", command, type(exc).__name__)
        reply = "That did not work just now. Please try again in a few minutes."
    _answer(db, bot, group_id, topic, sender_id, reply)


@sideeffects.handler(RUN, isolated=True, scrub=True)
def _run_later(db: Session, payload: dict[str, Any]) -> None:
    bot, group = db.get(Bot, payload.get("bot_id")), db.get(Group, payload.get("group_id"))
    sender = db.get(User, payload.get("user_id"))
    if bot is None or sender is None or sender.status != "active" or bot.status != "active":
        return
    try:
        args = crypto.decrypt(str(payload["sealed"]))
    except (KeyError, crypto.Unreadable):
        return
    if group is None or group.status == "archived" or not core.is_member(db, group.id, sender.id):
        return
    run_builtin(db, bot, group.id, sender.id, payload.get("topic") or "general", str(payload["command"]), args, utcnow())


def _start_builtin(db: Session, bot: Bot, group: Group, sender: User, topic: str, command: str, args: str,
                   now: datetime) -> bool:
    if not deliveries.rate_ok(db, bot.id, _member_scope(group.id, sender.id), COMMANDS_PER_MINUTE, now):
        return False
    if BUILTINS[bot.builtin_key or ""].after_commit:
        db.flush()
        sideeffects.enqueue(db, RUN, {"bot_id": bot.id, "group_id": group.id, "user_id": sender.id, "topic": topic,
                                      "command": command, "sealed": crypto.encrypt(args[:TEXT_MAX])})
    else:
        run_builtin(db, bot, group.id, sender.id, topic, command, args, now)
    return True


# ---- entry points -----------------------------------------------------------------------------------------------
def _sender(db: Session, payload: dict[str, Any]) -> User | None:
    """The human who wrote it. Bots and AI agents never trigger bots: no loops."""
    u = db.get(User, payload.get("user_id") or "")
    return u if u is not None and not u.is_agent and u.status == "active" else None


def dispatch(db: Session, payload: dict[str, Any], now: datetime | None = None) -> bool:
    """Route one group message. Returns True if a bot was given it."""
    now = now or utcnow()
    text = (payload.get("text") or "").strip()
    group, sender = _group_of(db, payload), _sender(db, payload)
    if not text or group is None or sender is None or group.status == "archived":
        return False
    if not core.is_member(db, group.id, sender.id):
        return False
    installs = installs_in(db, group.id)
    if not installs:
        return False
    topic = payload.get("topic") or "general"
    if text.startswith("@") and (hit := addressed_bot(text, [b for _i, b in installs])) is not None:
        bot, rest = hit
        if bot.kind == "builtin":
            command, args = split_command(bot, rest) if rest.startswith("/") else (None, rest)
            command = command if command in (bot.commands or []) else (bot.commands or [""])[0]
            return _start_builtin(db, bot, group, sender, topic, command or "", args, now)
        command, args = split_command(bot, rest)
        return _to_third_party(db, bot, "mention", sender, payload, command, args, now, group)
    if (m := _CMD.match(text)):
        command, args = m.group(1).lower(), (m.group(2) or "").strip()
        impl = by_command(command)
        for _i, bot in installs:
            if impl is not None and bot.builtin_key == impl.key:
                return _start_builtin(db, bot, group, sender, topic, command, args, now)
            if bot.kind == "third_party" and command in (bot.commands or []):
                return _to_third_party(db, bot, "command", sender, payload, command, args, now, group)
    hit_any = False
    for inst, bot in installs:  # ordinary messages: only where the admin turned it on AND this member agreed
        if bot.kind == "third_party" and (inst.config or {}).get("receive_all") and access.shares(
                db, group.id, bot.id, sender.id):
            hit_any = _to_third_party(db, bot, "all_messages", sender, payload, None, text, now, group) or hit_any
    return hit_any


def dispatch_dm(db: Session, payload: dict[str, Any], now: datetime | None = None) -> bool:
    """Route a message in a member-bot conversation to that bot. Returns True if the bot was given it."""
    now = now or utcnow()
    cid = payload.get("conversation_id")
    if not payload.get("is_dm") or not cid:
        return False
    row = db.scalars(select(BotDm).where(BotDm.conversation_id == str(cid))).first()
    sender = _sender(db, payload)
    if row is None or sender is None or sender.id != row.user_id:
        return False  # the bot's own replies (no Agora user) and anyone else are ignored
    bot = db.get(Bot, row.bot_id)
    text = (payload.get("text") or "").strip()
    if bot is None or not text or not access.can_use(db, sender.id, bot):
        return False
    if (hit := addressed_bot(text, [bot])) is not None:
        text = hit[1]
    command, args = split_command(bot, text)
    if bot.kind == "third_party":
        return _to_third_party(db, bot, "direct_message", sender, payload, command, args, now, row=row)
    if not deliveries.rate_ok(db, bot.id, _member_scope(row.id, sender.id), COMMANDS_PER_MINUTE, now):
        return False
    posting.queue_dm(db, bot, sender.id, dm.builtin_help(db, bot, sender.id))
    return True
