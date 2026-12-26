"""Errors the web and phone apps report: a daily count per app, release, screen pattern and error code, nothing else.

The browser sends `/chats/[groupId]`, never the address it was on, and a code: Next.js' digest (a hash that also stands
in the web server's own log) or a hash of where in the code it broke. The phone app sends the kind of error and the same
sort of code. Never the message, never a stack text. No user id, no session, no address of the caller: the request is
anonymous and the per-network limit is a keyed hash in the shared limiter. Anyone can call the route, so the shape is
checked and the number of different rows a day is bounded; the counts are a hint for staff, not evidence. Members can
turn reporting off in either app (the check is in the app: an opted-out app sends nothing).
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
RELEASE = r"^[A-Za-z0-9._+-]{0,40}$"
PLATFORMS = ("web", "ios", "android")
_ROUTE_RE, _DIGEST_RE, _RELEASE_RE = re.compile(ROUTE), re.compile(DIGEST), re.compile(RELEASE)
OTHER = "/[...]"
MAX_ROWS_PER_DAY = 200
KEEP_DAYS = 30
PER_MINUTE = 10  # per network


def allowed(app_state: Any, network_key: str) -> bool:
    return shared_limiter(app_state, "support_crash", PER_MINUTE, "read").allow(network_key)


def record(db: Session, route: str, digest: str, now: datetime | None = None, platform: str = "web",
           release: str = "") -> None:
    now = now or utcnow()
    day = f"{now:%Y-%m-%d}"
    if not _ROUTE_RE.fullmatch(route) or not _DIGEST_RE.fullmatch(digest):
        raise ValueError("not a route pattern or digest")
    if platform not in PLATFORMS or not _RELEASE_RE.fullmatch(release):
        raise ValueError("not an app or release")
    known = db.scalar(select(CrashCount.id).where(
        CrashCount.day == day, CrashCount.platform == platform, CrashCount.release == release,
        CrashCount.route == route, CrashCount.digest == digest))
    if known is None and int(db.scalar(select(func.count()).select_from(CrashCount)
                                       .where(CrashCount.day == day)) or 0) >= MAX_ROWS_PER_DAY:
        route, digest, release = OTHER, "", ""
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = insert(CrashCount).values(id=new_id(), day=day, platform=platform, release=release, route=route,
                                     digest=digest, count=1, created_at=now, updated_at=now)
    db.execute(stmt.on_conflict_do_update(index_elements=["day", "platform", "release", "route", "digest"],
                                          set_={"count": CrashCount.count + 1, "updated_at": now}))
    db.flush()


def summary(db: Session, days: int, now: datetime | None = None) -> dict[str, Any]:
    """The last `days` UTC days: every error kind, most frequent first, and totals per app release."""
    now = now or utcnow()
    since = f"{now - timedelta(days=days - 1):%Y-%m-%d}"
    C = CrashCount
    rows = db.execute(select(C.platform, C.release, C.route, C.digest, func.sum(C.count), func.max(C.day))
                      .where(C.day.in_(_days(now, days)))
                      .group_by(C.platform, C.release, C.route, C.digest)
                      .order_by(func.sum(C.count).desc(), C.platform, C.release, C.route, C.digest)).all()
    releases: dict[tuple[str, str], dict[str, Any]] = {}
    for platform, release, _, _, n, last in rows:
        r = releases.setdefault((platform, release), {"platform": platform, "release": release, "count": 0,
                                                      "kinds": 0, "last_day": last})
        r["count"] += int(n)
        r["kinds"] += 1
        r["last_day"] = max(r["last_day"], last)
    return {"since": since, "days": days, "total": sum(int(r[4]) for r in rows), "different": len(rows),
            "releases": sorted(releases.values(), key=lambda r: (r["last_day"], r["count"]), reverse=True),
            "items": [{"platform": r[0], "release": r[1], "route": r[2], "digest": r[3], "count": int(r[4]),
                       "last_day": r[5]} for r in rows[:100]]}


def _days(now: datetime, days: int) -> list[str]:
    return [f"{now - timedelta(days=i):%Y-%m-%d}" for i in range(days)]


def purge(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily job: counts older than KEEP_DAYS."""
    n = db.execute(delete(CrashCount).where(CrashCount.day.not_in(_days(now or utcnow(), KEEP_DAYS)))
                   .execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    return {"deleted": n}
