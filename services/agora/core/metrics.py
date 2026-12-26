"""Small-server request figures, kept in Agora's own database instead of a metrics stack.

The API counts each request in memory by route TEMPLATE (`/v1/questions/{question_id}`, never the address asked for)
and writes hourly totals to `core_request_stats` once a minute: how many, how many failed (5xx) and a latency
histogram. No ids, addresses or content.

For the week after a module is switched on (or widened to a new channel) it also notes which members used it, as a
keyed hash per module, so the staff "Health" screen can show how many tried it and how many did something with it.
The hashes exist for that week only: `staffaudit.feature_weeks` turns them into ranges and deletes them."""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import threading
from datetime import UTC, datetime, timedelta

from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint, delete, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import release
from .config import get_settings
from .db import Base, IdMixin, JSONType, session_factory
from .ids import new_id, utcnow

log = logging.getLogger("agora.metrics")

BOUNDS_MS = (50, 100, 250, 500, 1000, 2500, 5000)  # the last histogram bucket is everything slower
FLUSH_SECONDS = 60.0
KEEP_DAYS = 35
WINDOW = timedelta(days=7)
MAX_KEYS = 3000  # memory bound between two flushes
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class RequestStat(Base, IdMixin):
    __tablename__ = "core_request_stats"
    __table_args__ = (UniqueConstraint("hour", "method", "route", name="uq_core_request_stats_hour_method_route"),)

    hour: Mapped[str] = mapped_column(String(13), index=True)  # "2026-12-25T14" (UTC)
    method: Mapped[str] = mapped_column(String(8))
    route: Mapped[str] = mapped_column(String(160))
    module: Mapped[str] = mapped_column(String(40), index=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)  # 5xx only
    buckets: Mapped[list] = mapped_column(JSONType, default=list)


class FeatureSwitch(Base, IdMixin):
    """One row each time a module's channel changed, seen by the API."""

    __tablename__ = "core_feature_switches"

    module: Mapped[str] = mapped_column(String(40), index=True)
    channel: Mapped[str] = mapped_column(String(8))
    switched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    summary: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # ranges, once the week is over


class FeatureUser(Base, IdMixin):
    __tablename__ = "core_feature_users"
    __table_args__ = (UniqueConstraint("switch_id", "member_hash", name="uq_core_feature_users_switch_member"),)

    switch_id: Mapped[str] = mapped_column(String(64), index=True)
    member_hash: Mapped[str] = mapped_column(String(64))
    acted: Mapped[bool] = mapped_column(Boolean, default=False)


_lock = threading.Lock()
_flush_lock = threading.Lock()  # one writer at a time: the thread and the staff screen share the rows
_requests: dict[tuple[str, str, str, str], list] = {}  # (hour, method, route, module) -> [count, errors, buckets]
_uses: dict[tuple[str, str], bool] = {}  # (switch id, user id) -> did something
_open: dict[str, str] = {}  # module -> id of its switch row, while the week is running


def reset() -> None:
    """Tests only."""
    with _lock:
        _requests.clear()
        _uses.clear()
        _open.clear()


def bucket_of(ms: float) -> int:
    return next((i for i, bound in enumerate(BOUNDS_MS) if ms <= bound), len(BOUNDS_MS))


def percentile(buckets: list[int], q: float) -> int | None:
    """Upper bound in ms of the histogram bucket holding quantile `q`; None without data. Slower than the last bound
    reads as that bound + 1."""
    total = sum(buckets)
    if not total:
        return None
    seen = 0
    for i, n in enumerate(buckets):
        seen += n
        if seen >= q * total:
            return BOUNDS_MS[i] if i < len(BOUNDS_MS) else BOUNDS_MS[-1] + 1
    return BOUNDS_MS[-1] + 1


_WORD = re.compile(r"[a-z][a-z0-9_-]{0,40}")


def full_template(path: str, route: str, params: dict) -> str:
    """The whole route template. FastAPI reports only the innermost router's part (`/communities`, `/{question_id}`),
    so the mount prefixes are read from the path; anything there that is not a fixed word is never kept."""
    tail = [s for s in route.split("/") if s]
    segments = [s for s in path.split("/") if s]
    if ":path}" in route:
        head = segments[:2]  # a catch-all eats any number of segments: keep only "v1" and the module
        if tail[:len(head)] == head:
            head = []
    else:
        head = segments[:max(0, len(segments) - len(tail))]
    names = {str(v): k for k, v in params.items()}
    head = [f"{{{names[s]}}}" if s in names else s if _WORD.fullmatch(s) else "{x}" for s in head]
    return "/" + "/".join(head + tail)


def module_of_route(route: str) -> str:
    parts = route.split("/")
    return parts[2] if len(parts) > 2 and parts[1] == "v1" else "core"


def record(method: str, route: str, status: int, ms: float, user_id: str | None = None,
           now: datetime | None = None) -> None:
    """Count one request. `route` is the matched template; never raises."""
    now = now or utcnow()
    module = module_of_route(route)[:40]
    key = (f"{now:%Y-%m-%dT%H}", method[:8], route[:160], module)
    with _lock:
        row = _requests.get(key)
        if row is None:
            if len(_requests) >= MAX_KEYS:
                return
            row = _requests[key] = [0, 0, [0] * (len(BOUNDS_MS) + 1)]
        row[0] += 1
        row[1] += 1 if status >= 500 else 0
        row[2][bucket_of(ms)] += 1
        switch = _open.get(module)
        if switch and user_id and status < 400 and len(_uses) < MAX_KEYS * 4:
            _uses[(switch, user_id)] = _uses.get((switch, user_id), False) or method in WRITE_METHODS


def member_hash(switch_id: str, user_id: str) -> str:
    s = get_settings()
    secret = (s.secrets_key or s.internal_webhook_secret).encode()
    return hmac.new(secret, f"feature:{switch_id}:{user_id}".encode(), hashlib.sha256).hexdigest()


def latest_switches(db: Session) -> dict[str, FeatureSwitch]:
    out: dict[str, FeatureSwitch] = {}
    for row in db.scalars(select(FeatureSwitch).order_by(FeatureSwitch.switched_at, FeatureSwitch.id)):
        out[row.module] = row
    return out


def sync_switches(db: Session, now: datetime | None = None) -> None:
    """Note modules whose channel differs from the last one seen, and remember which weeks are running."""
    now = now or utcnow()
    latest = latest_switches(db)
    for name, mod in release.state().modules.items():
        row = latest.get(name)
        if (row is None and mod.channel == "off") or (row is not None and row.channel == mod.channel):
            continue
        latest[name] = row = FeatureSwitch(id=new_id(), module=name, channel=mod.channel, switched_at=now)
        db.add(row)
    db.flush()
    running = {name: row.id for name, row in latest.items()
               if row.channel != "off" and row.summary is None and _aware(row.switched_at) + WINDOW > now}
    with _lock:
        _open.clear()
        _open.update(running)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def flush(db: Session, now: datetime | None = None) -> int:
    """Write what was counted since the last call. Returns the number of hourly rows touched."""
    sync_switches(db, now)
    with _lock:
        requests, uses = dict(_requests), dict(_uses)
        _requests.clear()
        _uses.clear()
    for (hour, method, route, module), (count, errors, buckets) in requests.items():
        row = db.scalar(select(RequestStat).where(RequestStat.hour == hour, RequestStat.method == method,
                                                  RequestStat.route == route).with_for_update())
        if row is None:
            db.add(RequestStat(id=new_id(), hour=hour, method=method, route=route, module=module, count=count,
                               errors=errors, buckets=buckets))
        else:
            row.count += count
            row.errors += errors
            row.buckets = [a + b for a, b in zip(row.buckets, buckets, strict=True)]
    for (switch, user_id), acted in uses.items():
        h = member_hash(switch, user_id)
        seen = db.scalar(select(FeatureUser).where(FeatureUser.switch_id == switch, FeatureUser.member_hash == h))
        if seen is None:
            db.add(FeatureUser(id=new_id(), switch_id=switch, member_hash=h, acted=acted))
        elif acted:
            seen.acted = True
    db.flush()
    return len(requests)


def purge(db: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    cutoff = f"{now - timedelta(days=KEEP_DAYS):%Y-%m-%dT%H}"
    return db.execute(delete(RequestStat).where(RequestStat.hour < cutoff)
                      .execution_options(synchronize_session=False)).rowcount or 0


def flush_now() -> None:
    """Flush in its own session; a failure is logged and the counts of that minute are lost, nothing else."""
    with _flush_lock:
        db = session_factory()()
        try:
            flush(db)
            db.commit()
        except Exception:  # figures must never take the API down
            db.rollback()
            log.warning("request figures were not saved", exc_info=True)
        finally:
            db.close()


class Flusher:
    """Background thread of the API process. Not started on the shared in-memory SQLite of tests."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        from sqlalchemy.pool import StaticPool

        if isinstance(getattr(session_factory().kw.get("bind"), "pool", None), StaticPool):
            return
        self._thread = threading.Thread(target=self._loop, name="agora-metrics", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        flush_now()
        while not self._stop.wait(FLUSH_SECONDS):
            flush_now()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join(timeout=10)
        flush_now()
