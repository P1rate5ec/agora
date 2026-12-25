"""The AI rate limit: a sliding window counted when a request is admitted, not when it is finished.

`take` records the request and counts the window in one short transaction. On Postgres an advisory lock per key makes
concurrent requests queue for that moment; on SQLite the insert itself takes the one write lock. So N simultaneous
requests can never all pass the same old count, and a request that is still running is already counted.
A job of several bounded model calls (pre-screen, an AI room run) takes one slot for the whole job.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .models import RateHit

SYSTEM_RATE_PER_MINUTE = 120  # per purpose, for calls without an agent or owner
SYSTEM_RATE_PER_HOUR = 2000


def key_for(agent_id: str | None, owner_id: str | None, purpose: str) -> str:
    if agent_id:
        return f"agent:{agent_id}"
    return f"owner:{owner_id}" if owner_id else f"system:{purpose[:100]}"


def limits_for(key: str) -> tuple[int, int]:
    from . import runtime as rt

    if key.startswith("system:"):
        return SYSTEM_RATE_PER_MINUTE, SYSTEM_RATE_PER_HOUR
    return rt.RATE_LIMIT_PER_MINUTE, rt.RATE_LIMIT_PER_HOUR


def take(db: Session | None, key: str) -> None:
    """Admit one AI request for `key` or raise RateLimited (429). Nothing is recorded for a refused request."""
    from . import gateway
    from . import runtime as rt

    minute, hour = limits_for(key)
    now = rt._now()
    refused = False
    with gateway._ledger(db) as s:
        if s.get_bind().dialect.name == "postgresql":
            s.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": "agents.rate:" + key})
        hit = RateHit(key=key, created_at=now)
        s.add(hit)
        s.flush()
        for window, cap in ((timedelta(minutes=1), minute), (timedelta(hours=1), hour)):
            n = s.scalar(select(func.count(RateHit.id)).where(RateHit.key == key, RateHit.created_at >= now - window)) or 0
            if n > cap:
                refused = True
        if refused:
            s.delete(hit)
            s.flush()
    if refused:
        raise rt.RateLimited()
