"""When things are passed on. If an answer arrived the minute it was written, the asker could tell who was online, in
which time zone, or who had just been told about the inquiry. Everything from a former member waits for a set time."""
from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

THREAD_WAIT = timedelta(hours=12)
MESSAGE_WAIT = timedelta(hours=1)


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def next_day(now: datetime) -> datetime:
    """Noon UTC, 12 hours to two and a half days from now: when "someone will answer" is passed on."""
    t = aware(now) + THREAD_WAIT
    noon = t.replace(hour=12, minute=0, second=0, microsecond=0)
    return noon + timedelta(days=(1 if noon < t else 0) + secrets.randbelow(2))


def next_round(now: datetime) -> datetime:
    """The next of the four daily rounds (00, 06, 12, 18 UTC) at least an hour away: answers and messages."""
    t = aware(now) + MESSAGE_WAIT
    base = t.replace(hour=t.hour - t.hour % 6, minute=0, second=0, microsecond=0)
    return base if base >= t else base + timedelta(hours=6)
