"""How often the web app showed its error page: a daily count per route pattern and error digest, nothing else.

The browser sends `/chats/[groupId]`, never the address it was on, and Next.js' digest (a hash that also stands in the
web server's own log), never the message. No user id, no session, no address of the caller: the request is anonymous and
the per-network limit is a keyed hash in the shared limiter. Anyone can call the route, so the shape is checked and the
number of different rows a day is bounded; the counts are a hint for staff, not evidence.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from agora.core.ids import new_id, utcnow
from agora.core.ratelimit import shared_limiter

from .models import CrashCount

# "/" or up to eight segments, each a lower-case word of the app's own routes, or a placeholder: [groupId], [...].
ROUTE = r"^/$|^(/([a-z][a-z-]{0,30}|\[([A-Za-z]{1,30}|\.\.\.)\])){1,8}$"
DIGEST = r"^[A-Za-z0-9_-]{0,40}$"
_ROUTE_RE, _DIGEST_RE = re.compile(ROUTE), re.compile(DIGEST)
OTHER = "/[...]"
MAX_ROWS_PER_DAY = 200
KEEP_DAYS = 30
PER_MINUTE = 10  # per network


def allowed(app_state: Any, network_key: str) -> bool:
    return shared_limiter(app_state, "support_crash", PER_MINUTE, "read").allow(network_key)


def record(db: Session, route: str, digest: str, now: datetime | None = None) -> None:
    now = now or utcnow()
    day = f"{now:%Y-%m-%d}"
    if not _ROUTE_RE.fullmatch(route) or not _DIGEST_RE.fullmatch(digest):
        raise ValueError("not a route pattern or digest")
    known = db.scalar(select(CrashCount.id).where(CrashCount.day == day, CrashCount.route == route,
                                                  CrashCount.digest == digest))
    if known is None and int(db.scalar(select(func.count()).select_from(CrashCount)
                                       .where(CrashCount.day == day)) or 0) >= MAX_ROWS_PER_DAY:
        route, digest = OTHER, ""
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = insert(CrashCount).values(id=new_id(), day=day, route=route, digest=digest, count=1, created_at=now, updated_at=now)
    db.execute(stmt.on_conflict_do_update(index_elements=["day", "route", "digest"],
                                          set_={"count": CrashCount.count + 1, "updated_at": now}))
    db.flush()


def summary(db: Session, days: int, now: datetime | None = None) -> dict[str, Any]:
    """The last `days` UTC days, most frequent first."""
    now = now or utcnow()
    since = f"{now - timedelta(days=days - 1):%Y-%m-%d}"
    rows = db.execute(select(CrashCount.route, CrashCount.digest, func.sum(CrashCount.count), func.max(CrashCount.day))
                      .where(CrashCount.day.in_(_days(now, days)))
                      .group_by(CrashCount.route, CrashCount.digest)
                      .order_by(func.sum(CrashCount.count).desc(), CrashCount.route, CrashCount.digest)).all()
    return {"since": since, "days": days, "total": sum(int(r[2]) for r in rows), "different": len(rows),
            "items": [{"route": r[0], "digest": r[1], "count": int(r[2]), "last_day": r[3]} for r in rows[:100]]}


def _days(now: datetime, days: int) -> list[str]:
    return [f"{now - timedelta(days=i):%Y-%m-%d}" for i in range(days)]


def purge(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily job: counts older than KEEP_DAYS."""
    n = db.execute(delete(CrashCount).where(CrashCount.day.not_in(_days(now or utcnow(), KEEP_DAYS)))
                   .execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    return {"deleted": n}
