"""The module's operations in one place (routes, jobs and tests call these); the work is in the files next to it."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import Conflict
from agora.core.ids import utcnow

from . import access, deliveries, lifecycle, views
from .access import agents_paused
from .builtin import BUILTINS
from .dispatch import dispatch, dispatch_dm
from .installs import configure, install, list_for, set_sharing, uninstall
from .models import Bot
from .registry import delete_bot, ensure_builtins, my_bots, owned_bot, register_bot, rotate_secret, update_bot
from .registry import directory as directory_bots
from .views import bot_view as public_view

__all__ = ["BUILTINS", "access", "agents_paused", "configure", "delete_bot", "directory", "dispatch", "dispatch_dm",
           "ensure_builtins", "install", "lifecycle", "list_for", "my_bots", "owned_bot", "public_view", "register_bot",
           "rotate_secret", "run_due_ticks", "send_test", "set_sharing", "uninstall", "update_bot"]

TESTS_PER_MINUTE = 5


def directory(db: Session) -> list[dict[str, Any]]:
    return [views.bot_view(b) for b in directory_bots(db)]


def send_test(db: Session, bot: Bot) -> dict[str, Any]:
    """Queue a test delivery: the same signed request a real message makes, with sample text. Nothing is posted."""
    from fastapi import HTTPException

    if bot.status != "active" or not access.owner_active(db, bot):
        raise Conflict("turn the bot on first")
    if access.agents_paused(db):
        raise HTTPException(status_code=503, detail="Agora has paused bots for now; try again later")
    now = utcnow()
    if not deliveries.rate_ok(db, bot.id, "test", TESTS_PER_MINUTE, now):
        raise HTTPException(status_code=429, detail="wait a minute before the next test")
    body = {"test": True, "bot": {"id": bot.id, "handle": bot.handle}, "group": None,
            "message": {"id": None, "topic": "Test", "text": "This is a test from Agora.",
                        "sender": {"id": deliveries.sender_ref(bot.id, "test"), "display_name": "Agora test"}},
            "command": (bot.commands or [None])[0], "args": "", "sent_at": now.isoformat()}
    row = deliveries.queue(db, bot, "test", body)
    if row is None:
        raise Conflict("this bot cannot be tested right now")
    return deliveries.view(row)


def run_due_ticks(db: Session, now: datetime | None = None) -> int:
    """Job entry point: run scheduled work of every built-in bot. Returns the number of posts queued."""
    now = now or utcnow()
    return sum(b.tick(db, now) for b in BUILTINS.values())
