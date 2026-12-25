from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core.models import Group, User

from ..models import Bot, BotInstall
from ..posting import aware, queue_group_post
from ..schema import Field, value

log = logging.getLogger("agora.bots")


@dataclass(frozen=True)
class Private:
    """An answer only the member who asked may read: it goes into their direct messages with the bot."""

    text: str


@dataclass
class Ctx:
    db: Session
    group_id: str
    user_id: str
    topic: str
    args: str
    install: BotInstall
    now: datetime

    def is_admin(self) -> bool:
        m = core.membership(self.db, self.group_id, self.user_id)
        return bool(m and m.role == "admin")


def set_state(inst: BotInstall, **kw: Any) -> None:
    inst.state = {**(inst.state or {}), **kw}  # reassign so the JSON column is flagged dirty


def name_of(db: Session, user_id: str) -> str:
    u = db.get(User, user_id)
    return u.display_name if u and u.display_name and u.status == "active" else "A member"


def names_for(db: Session, user_ids: list[str], viewer_id: str) -> dict[str, str]:
    """{user id: name} for the people `viewer_id` may see; everyone else is left out."""
    from agora.modules.profile.api import visible_names

    return visible_names(db, user_ids, viewer_id)


def clip(text: str, n: int = 200) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


RETRY = timedelta(minutes=30)  # after a failed scheduled run


class BuiltinBot:
    key = ""
    name = ""
    handle = ""
    description = ""
    commands: tuple[str, ...] = ()
    interval_seconds = 0  # 0 = no scheduled work
    after_commit = False  # commands that search outside this transaction (arXiv, the matching index)
    settings: tuple[Field, ...] = ()
    help: tuple[tuple[str, str], ...] = ()  # (command, what it does)
    sees: tuple[str, ...] = ()  # "What this bot can see"
    does: tuple[str, ...] = ()  # "What it can do"

    def handle_command(self, command: str, ctx: Ctx) -> str | Private | None:
        return None

    def tick_install(self, db: Session, inst: BotInstall, now: datetime) -> str | None:
        return None

    def setting(self, inst: BotInstall, key: str) -> Any:
        return value(self.settings, inst.config, key)

    def interval(self, inst: BotInstall) -> int:
        try:
            return max(300, int(self.setting(inst, "interval_seconds") or self.interval_seconds))
        except (TypeError, ValueError):
            return self.interval_seconds

    def _next_mark(self, inst: BotInstall, now: datetime) -> datetime | None:
        """None = not due. Otherwise the time to store as this run: on the original rhythm (a daily post does not
        drift by the minutes the job runs late), or `now` after a longer gap."""
        last = aware(inst.last_tick_at)
        if last is None:
            return now
        step = timedelta(seconds=self.interval(inst))
        if now - last < step:
            return None
        return last + step if now - last < step * 2 else now

    def tick(self, db: Session, now: datetime) -> int:
        """Run scheduled work for every install that is due. Returns how many posts were queued. The run is claimed
        with a conditional UPDATE and committed together with its post: two workers never post the same thing."""
        from agora.jobs import commit_point

        if not self.interval_seconds:
            return 0
        posted = 0
        rows = db.execute(select(BotInstall.id).join(Bot, Bot.id == BotInstall.bot_id).join(
            Group, Group.id == BotInstall.group_id).where(
            Bot.builtin_key == self.key, Bot.status == "active", Group.status != "archived")).scalars().all()
        for inst_id in rows:
            posted += self._tick_one(db, inst_id, now)
            commit_point(db)
        return posted

    def _tick_one(self, db: Session, inst_id: str, now: datetime) -> int:
        inst = db.get(BotInstall, inst_id, populate_existing=True)
        mark = self._next_mark(inst, now) if inst is not None else None
        if inst is None or mark is None:
            return 0
        same = BotInstall.last_tick_at.is_(None) if inst.last_tick_at is None else BotInstall.last_tick_at == inst.last_tick_at
        got = db.execute(update(BotInstall).where(BotInstall.id == inst_id, same).values(last_tick_at=mark)
                         .execution_options(synchronize_session=False))
        if got.rowcount != 1:  # type: ignore[attr-defined]
            return 0
        db.refresh(inst)
        try:
            with db.begin_nested():
                text = self.tick_install(db, inst, now)
                bot = db.get(Bot, inst.bot_id)
                done = bool(text and bot and queue_group_post(db, bot, inst.group_id, self.setting(inst, "topic") or "bots", text))
        except Exception as exc:  # noqa: BLE001 - one group's failure never stops the others
            log.error("scheduled run failed for %s (%s)", self.key, type(exc).__name__)
            db.refresh(inst)
            inst.last_tick_at = now - timedelta(seconds=self.interval(inst)) + min(
                RETRY, timedelta(seconds=self.interval(inst)))
            db.flush()
            return 0
        return int(done)
