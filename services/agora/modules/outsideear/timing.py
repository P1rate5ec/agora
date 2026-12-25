"""Random delays, so the moment something arrives says little about when the other person did it."""
from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from agora.core.ids import utcnow

OFFER_DELAY = (20, 240)  # minutes from a question to an adviser seeing it
NUDGE_DELAY = (2, 20)  # minutes from a reply to the notification about it
SHOW_DELAY = (2, 20)  # minutes until the other side sees a reply or an acceptance, even when they reload the page
END_DELAY = (60, 1440)  # minutes from an account being suspended or paused to its conversations closing
BATCH_MINUTES = 15  # deliveries fall on quarter hours, together with everyone else's

OFFER_LIFE = timedelta(days=3)
SEARCH_LIFE = timedelta(days=10)
CONVERSATION_DAYS = 30
CLOSED_GRACE = timedelta(days=7)
REPORT_LIFE = timedelta(days=180)
REPORT_DONE_LIFE = timedelta(days=30)
AVOID_LIFE = timedelta(days=365)


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def later(span: tuple[int, int], now: datetime | None = None) -> datetime:
    """A random moment within `span` minutes from now, moved on to the next batch. A (0, 0) span means now."""
    now = now or utcnow()
    lo, hi = span
    if hi <= 0:
        return now
    at = now + timedelta(minutes=lo, seconds=secrets.randbelow(max(1, (hi - lo) * 60)))
    return _next_batch(at)


def _next_batch(at: datetime) -> datetime:
    step = BATCH_MINUTES * 60
    return datetime.fromtimestamp((int(at.timestamp()) // step + 1) * step, tz=UTC)


def shown_at(sent: datetime, key: str) -> datetime:
    """When the other side may see something sent at `sent`: like `later`, but always the same for one item (`key` is
    its random id), so nothing needs storing."""
    lo, hi = SHOW_DELAY
    if hi <= 0:
        return aware(sent)
    spread = int.from_bytes(hashlib.sha256(f"outsideear-shown:{key}".encode()).digest()[:4], "big") % max(1, (hi - lo) * 60)
    return _next_batch(aware(sent) + timedelta(minutes=lo, seconds=spread))


def day(dt: datetime | None) -> str | None:
    """A date without a time of day: what the other side may see."""
    return aware(dt).date().isoformat() if dt else None
