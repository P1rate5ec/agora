"""One address the relay turned away for now (4xx to its recipient: full mailbox, greylisting) waits by itself; it must
not hold up everyone else. Each such answer makes its wait longer, and after `MAX_TRIES` (about two and a half days)
it is treated like a permanent refusal.

A relay that limits US answers the same way to every address. So when `RELAY_AFTER` addresses in a row are turned away
in one run, it is taken as trouble with the relay: the run stops and the shared back-off applies (jobs.next_attempt_at).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_

FIRST_WAIT = timedelta(minutes=10)
LONGEST_WAIT = timedelta(hours=12)
MAX_TRIES = 10
RELAY_AFTER = 3


def due(model: Any, now: datetime) -> Any:
    return or_(model.next_try_at.is_(None), model.next_try_at <= now)


def after(tries: int, now: datetime) -> dict[str, Any] | None:
    """Column values for a row turned away once more after `tries` earlier times, or None: give up."""
    if tries + 1 >= MAX_TRIES:
        return None
    return {"tries": tries + 1, "next_try_at": now + min(FIRST_WAIT * 2**tries, LONGEST_WAIT)}
