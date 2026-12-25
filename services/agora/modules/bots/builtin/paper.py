from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from agora.core import groups as core

from ..models import BotInstall
from ..schema import Field, topic_field
from .base import BuiltinBot, Ctx, set_state
from .papers import fetch_papers, render

NO_TOPICS = ("I do not know this group's topics yet. A group admin can set them in the bot's settings on the group's page, "
             "or members can add public topics to their profiles.")


def group_topics(db: Session, inst: BotInstall) -> list[str]:
    """The topics an admin set, else the most common ones on the members' PUBLIC profiles."""
    cfg = (inst.config or {}).get("topics")
    if cfg:
        return [str(t) for t in cfg][:8]
    counts: Counter[str] = Counter()
    try:
        from agora.modules.profile.api import visible_profile

        for uid in core.member_ids(db, inst.group_id, humans_only=True):
            prof = visible_profile(db, uid, None) or {}
            counts.update({str(t).lower() for t in (prof.get("topics") or []) if isinstance(t, str)})
    except Exception:  # noqa: BLE001 - profiles unavailable: ask for topics instead
        return []
    return [t for t, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]


class PaperOfTheDayBot(BuiltinBot):
    key, name, handle = "paper_of_the_day", "Paper of the day", "paperoftheday"
    description = "Posts one paper a day that fits the group's topics. /paper posts one now."
    commands = ("paper",)
    interval_seconds = 86400
    after_commit = True
    settings = (
        Field("topics", "Topics", "list", "Leave empty to use the topics members show publicly on their profiles.", (), 60, 8),
        Field("interval_seconds", "How often", "choice", "", 86400, options=((86400, "Every day"), (7 * 86400, "Once a week"))),
        topic_field())
    help = (("/paper", "Posts a paper for this group now"),)
    sees = ("The /paper messages people send it",
            ("The topics set for it, or topics members show publicly on "
             "their profiles. Agora sends them to arXiv to search"))
    does = ("Posts a paper in the group's chat",)

    def _pick(self, db: Session, inst: BotInstall, topics: list[str], now: datetime) -> str | None:
        seen = list((inst.state or {}).get("seen", []))
        for p in fetch_papers(db, topics, [], now - timedelta(days=30)):
            if p["id"] not in seen:
                set_state(inst, seen=(seen + [p["id"]])[-400:])
                return "Paper of the day\n" + render(p)
        return None

    def handle_command(self, command: str, ctx: Ctx) -> str | None:
        topics = group_topics(ctx.db, ctx.install)
        if not topics:
            return NO_TOPICS
        return self._pick(ctx.db, ctx.install, topics, ctx.now) or f"No new paper found for {', '.join(topics)}. Try again tomorrow."

    def tick_install(self, db: Session, inst: BotInstall, now: datetime) -> str | None:
        topics = group_topics(db, inst)
        return self._pick(db, inst, topics, now) if topics else None
