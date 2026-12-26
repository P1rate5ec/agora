"""Stand-ins for the chat and feed engines in load tests: indexed (the test fakes scan every post) and as slow as a real
engine's answer. Never used by the app itself; scripts/load/serve.py installs them."""
from __future__ import annotations

import os
import random
import time
from collections import Counter
from typing import Any

from agora.core.bridge import FakeChatBridge, FakeSocialBridge

CALLS: Counter[str] = Counter()


def wait(name: str, ms: float) -> None:
    CALLS[name] += 1
    time.sleep(ms * random.uniform(0.7, 1.6) / 1000)


class LoadSocial(FakeSocialBridge):
    """Posts come from the feed index in the database; a member follows whoever `follows` says."""

    def __init__(self, posts: list[dict[str, Any]], ms: float) -> None:
        super().__init__()
        self.ms, self.recent = ms, posts  # newest first
        self.by_id = {p["id"]: p for p in posts}
        self.by_account: dict[str, list[dict[str, Any]]] = {}
        for p in posts:
            self.by_account.setdefault(p["account_id"], []).append(p)
        self.accounts = sorted(self.by_account)

    def _rec(self, name: str, *a: Any, **k: Any) -> None:
        return None  # the fake keeps every call for ever: a memory leak in a long run

    def following(self, account_id: str) -> list[str]:
        wait("feed.following", self.ms)
        start = hash(account_id) % max(1, len(self.accounts))
        return self.accounts[start:start + 40]

    def _page(self, rows: list[dict[str, Any]], limit: int, max_id: str | None) -> list[dict[str, Any]]:
        if max_id:
            at = next((i for i, p in enumerate(rows) if p["id"] == max_id), len(rows))
            rows = rows[at + 1:]
        return [dict(p) for p in rows[:limit]]

    def home_timeline(self, account_id: str, limit: int = 40, max_id: str | None = None) -> list[dict[str, Any]]:
        wait("feed.home_timeline", self.ms)
        return self._page(self.recent[hash(account_id) % 500:][:800], limit, max_id)

    def public_timeline(self, limit: int = 40, max_id: str | None = None,
                        as_account: str | None = None) -> list[dict[str, Any]]:
        wait("feed.public_timeline", self.ms)
        return self._page(self.recent[:800], limit, max_id)

    def account_statuses(self, account_id: str, target_account_id: str, limit: int = 20,
                         max_id: str | None = None) -> list[dict[str, Any]]:
        wait("feed.account_statuses", self.ms)
        return self._page(self.by_account.get(target_account_id, []), limit, max_id)

    def get_status(self, status_id: str, as_account: str | None = None) -> dict[str, Any] | None:
        wait("feed.get_status", self.ms)
        return self.by_id.get(status_id)

    def status_as(self, account_id: str, status_id: str) -> dict[str, Any] | None:
        return self.get_status(status_id)

    def statuses_as(self, account_id: str, status_ids: list[str]) -> list[dict[str, Any]]:
        wait("feed.statuses_as", self.ms)
        return [dict(self.by_id[i]) for i in status_ids if i in self.by_id]

    def search_statuses(self, query: str, limit: int = 20, account_id: str | None = None) -> list[dict[str, Any]]:
        wait("feed.search", self.ms)
        q = query.lower()
        return [dict(p) for p in self.recent[:3000] if q in p["text"].lower()][:limit]


class LoadChat(FakeChatBridge):
    def __init__(self, ms: float) -> None:
        super().__init__()
        self.ms = ms

    def _rec(self, name: str, *a: Any, **k: Any) -> None:
        return None

    def recent_conversations(self, zulip_user_id: str, channel_ids: list[str], per_conversation: int = 50,
                             dm_window: int = 300) -> dict[str, Any]:
        wait("chat.recent_conversations", self.ms)
        def msgs(cid: str) -> list[dict[str, Any]]:
            return [{"id": str(1000 + i), "sender_id": f"z{i % 5}", "sender_name": f"Member {i % 5}", "topic": "general",
                     "content": f"Message {i} in {cid[:6]}: notes on the last run", "timestamp": 1766600000 + i,
                     "read": None} for i in range(per_conversation)]
        return {"scope": "bridge", "conversations": [
            {"conversation_id": c, "kind": "channel", "name": c, "messages": msgs(c)} for c in dict.fromkeys(channel_ids)]}

    def search_messages(self, zulip_user_id: str, query: str, limit: int = 20) -> list[dict[str, Any]]:
        wait("chat.search", self.ms)
        return []


def install() -> None:
    """Read the newest posts from the database and use the stand-ins. AGORA_LOAD_ENGINE_MS: answer time (default 60)."""
    from sqlalchemy import select

    from agora.core.bridge import set_bridges
    from agora.core.db import session_factory
    from agora.modules.feed.models import FeedPost

    ms = float(os.environ.get("AGORA_LOAD_ENGINE_MS", "60"))
    with session_factory()() as db:
        rows = db.execute(select(FeedPost.status_id, FeedPost.account_id, FeedPost.text, FeedPost.posted_at,
                                 FeedPost.visibility).order_by(FeedPost.posted_at.desc()).limit(10000)).all()
    posts = [{"id": r[0], "account_id": r[1], "text": r[2], "created_at": r[3].isoformat() if r[3] else "",
              "visibility": r[4], "replies": 0, "reblogs": 0, "favourites": 1, "url": f"https://feed.invalid/{r[0]}",
              "in_reply_to_id": None, "media": []} for r in rows]
    set_bridges(chat=LoadChat(ms), social=LoadSocial(posts, ms))
