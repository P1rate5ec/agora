from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import BotInstall
from ..schema import Field, topic_field
from .base import BuiltinBot, Ctx, set_state
from .papers import LOOKBACK, fetch_papers, render

MAX_SUBS = 10
SHOWN = 5
_CAT = re.compile(r"^cat:[a-z-]+(\.[a-z-]+)?$", re.IGNORECASE)
USAGE = "Usage: /arxiv add <keyword or cat:cs.LG> | remove <keyword> | list"


def watched(inst: BotInstall) -> list[str]:
    return [str(s) for s in ((inst.config or {}).get("watch") or [])]


class ArxivWatcherBot(BuiltinBot):
    key, name, handle = "arxiv_watcher", "arXiv watcher", "arxivwatcher"
    description = "Posts new arXiv papers for the group's keywords and categories: /arxiv add|remove|list <keyword or cat:cs.LG>"
    commands = ("arxiv",)
    interval_seconds = 6 * 3600
    settings = (
        Field("watch", "Watch for", "list", "Keywords, or arXiv categories written like cat:cs.LG.", (), 60, MAX_SUBS),
        Field("interval_seconds", "How often to look", "choice", "", 6 * 3600,
              options=((6 * 3600, "Four times a day"), (86400, "Once a day"), (7 * 86400, "Once a week"))),
        topic_field())
    help = (("/arxiv add causal inference", "Watch for a keyword"), ("/arxiv add cat:cs.LG", "Watch an arXiv category"),
            ("/arxiv remove causal inference", "Stop watching"), ("/arxiv list", "Show what is watched"))
    sees = ("The /arxiv messages people send it", "The keywords and categories you set. Agora sends them to arXiv to search")
    does = ("Posts new papers in the group's chat",)

    def handle_command(self, command: str, ctx: Ctx) -> str | None:
        parts = ctx.args.strip().split(None, 1)
        sub = parts[0].lower() if parts else "list"
        arg = " ".join(parts[1].split()) if len(parts) > 1 else ""
        subs = watched(ctx.install)
        if len(arg) > 60:
            return "Use at most 60 characters."
        if sub == "add" and arg:
            if arg.lower().startswith("cat:") and not _CAT.match(arg):
                return "Write a category like cat:cs.LG."
            if arg.lower() not in (s.lower() for s in subs):
                if len(subs) >= MAX_SUBS:
                    return f"This group already watches {MAX_SUBS} things. Remove one first."
                self._save(ctx.install, [*subs, arg])
            return f"Watching: {', '.join(watched(ctx.install))}"
        if sub == "remove" and arg:
            left = [s for s in subs if s.lower() != arg.lower()]
            if len(left) == len(subs):
                return f"This group does not watch \"{arg}\". " + self._listing(subs)
            self._save(ctx.install, left)
            return "Removed. " + self._listing(left)
        if sub == "list":
            return self._listing(subs)
        return USAGE

    @staticmethod
    def _save(inst: BotInstall, subs: list[str]) -> None:
        inst.config = {**{k: v for k, v in (inst.config or {}).items() if k != "watch"}, **({"watch": subs} if subs else {})}

    @staticmethod
    def _listing(subs: list[str]) -> str:
        return "Watching: " + (", ".join(subs) if subs else "nothing yet. Use `/arxiv add <keyword or cat:cs.LG>`")

    def tick_install(self, db: Session, inst: BotInstall, now: datetime) -> str | None:
        subs = watched(inst)
        if not subs:
            return None
        cats = [s[4:] for s in subs if s.lower().startswith("cat:")]
        kws = [s for s in subs if not s.lower().startswith("cat:")]
        seen = [str(s) for s in (inst.state or {}).get("seen", [])]
        found = fetch_papers(db, kws, cats, now - LOOKBACK)
        known, ids = set(seen), {p["id"] for p in found}
        fresh = [p for p in found if p["id"] not in known]
        if not fresh:
            return None
        set_state(inst, seen=([s for s in seen if s not in ids] + [p["id"] for p in found])[-1000:])
        more = len(fresh) - SHOWN
        return ("New on arXiv for this group:\n" + "\n".join(f"- {render(p)}" for p in fresh[:SHOWN])
                + (f"\nand {more} more. Narrower keywords give a shorter list." if more > 0 else ""))
