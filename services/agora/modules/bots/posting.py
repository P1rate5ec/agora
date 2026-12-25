"""What bots write into chat: labels, policy checks, and the after-commit outbox that sends it.

`queue_group_post` and `queue_dm` only record the message (encrypted) in the caller's transaction; the side effect
checks everything again when it runs and sends it. A message that could not be sent within MAX_AGE is dropped: an
old answer or reminder helps nobody. Delivery is at least once: if the chat engine takes a message and its answer is
lost, that message can appear twice."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core import sideeffects
from agora.core.bridge import get_chat_bridge
from agora.core.ids import utcnow
from agora.core.models import Group, User

from . import crypto, identity
from .models import Bot, BotInstall
from .webhook import MAX_REPLY_CHARS

GROUP_POST, DIRECT = "bots.post", "bots.direct"
MAX_AGE = timedelta(hours=2)
_MENTION = re.compile(r"@(?=_?\*)")


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def safe_text(text: str) -> str:
    """Trimmed, and no working mentions: a bot can write a name but never ping a person, a group or everyone."""
    return _MENTION.sub("@\u200b", (text or "").strip()[:MAX_REPLY_CHARS])


def label(bot: Bot, text: str, note: bool = False) -> str:
    """`note`: a notice from Agora about the bot, not the bot's own words."""
    if note:
        return f"[Agora] {text}"
    return f"[Third-party bot: {bot.name}] {text}" if bot.kind == "third_party" else text


def text_allowed(text: str) -> bool:
    """The content filter for third-party text. Closed when the filter cannot be asked."""
    try:
        from agora.modules.moderation.api import check_text

        return bool(check_text(text)[0])
    except Exception:  # noqa: BLE001 - "cannot check" is never "allowed"
        return False


def may_post(db: Session, bot: Bot, group: Group | None) -> bool:
    if group is None or group.status == "archived" or bot.status != "active":
        return False
    if bot.kind == "third_party" and group.ai_policy != "post":  # it may be AI: the group's AI setting decides
        return False
    return db.scalar(select(BotInstall.id).where(BotInstall.group_id == group.id, BotInstall.bot_id == bot.id)) is not None


def queue_group_post(db: Session, bot: Bot, group_id: str, topic: str, text: str, note: bool = False) -> bool:
    text = safe_text(text)
    if not text or not may_post(db, bot, db.get(Group, group_id)):
        return False
    if bot.kind == "third_party" and not note and not text_allowed(text):
        return False
    db.flush()
    sideeffects.enqueue(db, GROUP_POST, {"bot_id": bot.id, "group_id": group_id, "topic": (topic or "general")[:60],
                                         "sealed": crypto.encrypt(text), "at": utcnow().isoformat(), "note": note})
    return True


def queue_dm(db: Session, bot: Bot, user_id: str, text: str, note: bool = False) -> bool:
    text = safe_text(text)
    if not text or bot.status != "active":
        return False
    if bot.kind == "third_party" and not note and not text_allowed(text):
        return False
    db.flush()
    sideeffects.enqueue(db, DIRECT, {"bot_id": bot.id, "user_id": user_id, "sealed": crypto.encrypt(text),
                                     "at": utcnow().isoformat(), "note": note})
    return True


def _open(payload: dict[str, Any]) -> str | None:
    """The text, or None when it is too old or cannot be read any more."""
    try:
        if utcnow() - datetime.fromisoformat(str(payload["at"])) > MAX_AGE:
            return None
        return crypto.decrypt(str(payload["sealed"]))
    except (KeyError, ValueError, crypto.Unreadable):
        return None


@sideeffects.handler(GROUP_POST, isolated=True, scrub=True)
def _send_group(db: Session, payload: dict[str, Any]) -> None:
    text = _open(payload)
    bot, group = db.get(Bot, payload.get("bot_id")), db.get(Group, payload.get("group_id"))
    if text is None or bot is None or group is None or not may_post(db, bot, group):
        return
    if not group.zulip_channel_id:
        if core.channel_pending(db, group.id):
            raise RuntimeError("group channel not ready")  # retried with backoff
        return
    get_chat_bridge().send_channel_message(group.zulip_channel_id, payload.get("topic") or "general", label(bot, text, bool(payload.get("note"))),
                                           as_bot=identity.sender(bot))


@sideeffects.handler(DIRECT, isolated=True, scrub=True)
def _send_dm(db: Session, payload: dict[str, Any]) -> None:
    from . import dm

    text = _open(payload)
    bot, user = db.get(Bot, payload.get("bot_id")), db.get(User, payload.get("user_id"))
    if text is None or bot is None or user is None or user.status != "active" or not dm.can_use(db, user.id, bot):
        return
    row, _created = dm.ensure(db, user, bot)
    get_chat_bridge().send_dm(row.conversation_id, label(bot, text, bool(payload.get("note"))), as_bot=identity.sender(bot))
