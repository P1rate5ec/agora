"""The waiting period after a declined or withdrawn connect request, before the same person may ask again.

Config: `AGORA_REQUESTS_DECLINE_COOLDOWN_DAYS` (30; doubles with each further decline, at most a year) and
`AGORA_REQUESTS_WITHDRAW_COOLDOWN_DAYS` (7). 0 switches one off."""
from __future__ import annotations

import logging
import math
import os
from datetime import UTC, date, datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from .models import ConnectRequest

MAX_WAIT = timedelta(days=365)
log = logging.getLogger(__name__)


def _days(name: str, default: int) -> timedelta:
    """The setting in days (0 or less: off); `default` when it is unset, empty or not a usable number."""
    raw = os.environ.get(name, "").strip()
    if raw:
        try:
            days = float(raw)
            if math.isfinite(days):
                return timedelta(days=max(0.0, days))
        except (ValueError, OverflowError):  # not a number, or too large to be a period
            pass
        log.warning("unusable %s; using %s days", name, default)
    return timedelta(days=default)


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def ask_again_on(db: Session, from_id: str, to_id: str) -> date | None:
    """The first day (UTC) `from_id` may send `to_id` a new request, or None when they may now. Counts the requests
    `from_id` sent that were declined or withdrawn since the two were last connected. It is one-way: the person who
    declined can still reach out themselves."""
    R = ConnectRequest
    decline = _days("AGORA_REQUESTS_DECLINE_COOLDOWN_DAYS", 30)
    withdraw = _days("AGORA_REQUESTS_WITHDRAW_COOLDOWN_DAYS", 7)
    since = db.execute(select(func.max(R.responded_at)).where(R.status == "accepted", or_(
        and_(R.from_user_id == from_id, R.to_user_id == to_id),
        and_(R.from_user_id == to_id, R.to_user_id == from_id)))).scalar_one()
    rows = db.execute(select(R.status, R.responded_at).where(
        R.from_user_id == from_id, R.to_user_id == to_id, R.status.in_(("declined", "withdrawn")),
        R.responded_at.is_not(None))).all()
    rows = [(st, _utc(at)) for st, at in rows if since is None or _utc(at) > _utc(since)]
    declined = sorted(at for st, at in rows if st == "declined")
    ends = [at + withdraw for st, at in rows if st == "withdrawn" and withdraw]
    if declined and decline:  # each further decline doubles the wait, up to a year
        ends.append(declined[-1] + min(decline * 2 ** min(len(declined) - 1, 10), MAX_WAIT))
    if not ends:
        return None
    end = max(ends)
    day = end.date() if end.time() == time.min else end.date() + timedelta(days=1)
    return day if _utc(utcnow()).date() < day else None


def check_may_ask_again(db: Session, from_id: str, to_id: str) -> None:
    """Refuse (429) inside the waiting period, saying only when asking is possible again."""
    day = ask_again_on(db, from_id, to_id)
    if day is not None:
        raise HTTPException(status_code=429, detail=f"You can ask again on {day.day} {day:%B %Y}.")
