"""The staff "Health" screen: is everything working, what is slow, what is queued, and how each newly switched-on
feature did in its first week (Kimi promotion requirement 6).

Numbers of people, reports and opt-outs are ranges of five (the Launch page's rule, `launch.low_of`), so no small
group can be worked out. Request figures come from `agora.core.metrics`: route templates and counts only."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core import events, metrics
from agora.core.ids import utcnow
from agora.core.models import JobRun
from agora.core.sideeffects import SideEffect

from .launch import _ask, aware, low_of
from .launch_view import people

WORKER_LATE = timedelta(minutes=10)
MIN_REQUESTS = 20  # no rate or percentile is shown for fewer: one slow request would be the whole story
SLOW_MS = 1000
ERROR_RATE_WARN = 1.0  # percent
FEATURE_DAYS = 90  # how long a finished week stays on the screen


def _item(key: str, label: str, state: str, text: str) -> dict[str, str]:
    return {"key": key, "label": label, "state": state, "text": text}


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _totals(rows: list) -> tuple[int, int, list[int]]:
    buckets = [0] * (len(metrics.BOUNDS_MS) + 1)
    count = errors = 0
    for r in rows:
        count, errors = count + r.count, errors + r.errors
        buckets = [a + b for a, b in zip(buckets, r.buckets, strict=True)]
    return count, errors, buckets


def _rate(errors: int, count: int) -> float | None:
    return round(100 * errors / count, 2) if count >= MIN_REQUESTS else None


def _queues(db: Session, now: datetime) -> dict[str, Any]:
    stats = events.outbox_stats(db, now)
    side = dict(db.execute(select(SideEffect.status, func.count()).group_by(SideEffect.status)).all())
    return {"events_waiting": int(stats["counts"].get("pending", 0)), "events_dead": int(stats["counts"].get("dead", 0)),
            "tasks_waiting": int(side.get("pending", 0)), "tasks_dead": int(side.get("dead", 0)),
            "oldest_event_waiting_s": stats["oldest_pending_s"]}


def _status(db: Session, now: datetime, queues: dict[str, Any], rate: float | None, errors: int,
            count: int) -> list[dict[str, str]]:
    from agora.main import FAILED_MODULES

    out = [_item("database", "Database", "ok", "Answering.")]
    newest = db.scalar(select(func.max(JobRun.last_started_at)))
    if newest is None:
        out.append(_item("worker", "Background worker", "down", "Has never run. Nothing periodic is happening."))
    elif now - aware(newest) > WORKER_LATE:
        minutes = int((now - aware(newest)).total_seconds() // 60)
        out.append(_item("worker", "Background worker", "down", f"Silent for {minutes} minutes."))
    else:
        out.append(_item("worker", "Background worker", "ok", "Running."))
    failing = sorted(db.scalars(select(JobRun.name).where(JobRun.last_status == "error")))
    out.append(_item("jobs", "Scheduled jobs", "warn" if failing else "ok",
                     f"Failing on the last run: {', '.join(failing)}." if failing else "The last runs all worked."))
    dead = queues["events_dead"] + queues["tasks_dead"]
    out.append(_item("dead", "Stuck deliveries", "warn" if dead else "ok",
                     f"{_n(dead, 'delivery has', 'deliveries have')} given up. See Delivery." if dead
                     else "Nothing has given up."))
    age = queues["oldest_event_waiting_s"]
    late = age is not None and age > WORKER_LATE.total_seconds()
    waiting = queues["events_waiting"] + queues["tasks_waiting"]
    out.append(_item("queue", "Queue", "warn" if late else "ok",
                     f"{_n(waiting, 'item', 'items')} waiting" + (f", the oldest for {int(age // 60)} minutes." if late
                                                                  else ".")))
    if rate is None:
        out.append(_item("errors", "Server errors, last 24 hours", "warn" if errors else "ok",
                         f"{_n(errors, 'request', 'requests')} failed out of {count}."))
    else:
        out.append(_item("errors", "Server errors, last 24 hours", "warn" if rate >= ERROR_RATE_WARN else "ok",
                         f"{rate}% of requests failed ({errors} of {count})."))
    if FAILED_MODULES:
        out.append(_item("modules", "Parts of Agora", "down",
                         f"Failed to load: {', '.join(sorted(FAILED_MODULES))}."))
    return out


def _slowest(rows: list) -> list[dict[str, Any]]:
    by_route: dict[tuple[str, str], list] = {}
    for r in rows:
        by_route.setdefault((r.method, r.route), []).append(r)
    out = []
    for (method, route), group in by_route.items():
        count, errors, buckets = _totals(group)
        if count >= MIN_REQUESTS:
            out.append({"method": method, "route": route, "requests": count, "errors": errors,
                        "p50_ms": metrics.percentile(buckets, 0.5), "p95_ms": metrics.percentile(buckets, 0.95)})
    return sorted(out, key=lambda r: (-r["p95_ms"], -r["requests"], r["route"]))[:10]


def week_numbers(db: Session, switch: metrics.FeatureSwitch, now: datetime) -> dict[str, Any]:
    """The first week of one switch, up to `now`. Already suppressed: safe to store."""
    from agora.modules.moderation import api as moderation
    from agora.modules.notifications import api as notifications

    start = aware(switch.switched_at)
    end = start + metrics.WINDOW
    S, U = metrics.RequestStat, metrics.FeatureUser
    rows = list(db.scalars(select(S).where(S.module == switch.module, S.hour >= f"{start:%Y-%m-%dT%H}",
                                           S.hour < f"{end:%Y-%m-%dT%H}")))
    count, errors, buckets = _totals(rows)
    used = db.scalar(select(func.count()).select_from(U).where(U.switch_id == switch.id)) or 0
    acted = db.scalar(select(func.count()).select_from(U).where(U.switch_id == switch.id, U.acted.is_(True))) or 0
    reports = _ask(lambda: moderation.reports_about(db, switch.module, start, min(end, now)), 0)
    off = _ask(lambda: notifications.opted_out_of(db, switch.module, start), 0)

    def cell(n: int) -> dict[str, Any]:
        return {"low": low_of(n), "text": people(low_of(n))}

    return {"used": cell(used), "acted": cell(acted), "reports": cell(reports), "opted_out": cell(off),
            "requests": count, "errors": errors, "error_rate": _rate(errors, count),
            "p95_ms": metrics.percentile(buckets, 0.95) if count >= MIN_REQUESTS else None}


def _features(db: Session, now: datetime) -> list[dict[str, Any]]:
    out = []
    for row in metrics.latest_switches(db).values():
        start = aware(row.switched_at)
        if row.channel == "off" or now - start > timedelta(days=FEATURE_DAYS):
            continue
        running = row.summary is None and now < start + metrics.WINDOW
        numbers = row.summary or week_numbers(db, row, now)
        out.append({"module": row.module, "channel": row.channel, "switched_at": start.isoformat(),
                    "week_over": not running, "numbers": numbers})
    return sorted(out, key=lambda f: (f["switched_at"], f["module"]), reverse=True)


def view(db: Session, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    S = metrics.RequestStat
    rows = list(db.scalars(select(S).where(S.hour >= f"{now - timedelta(hours=23):%Y-%m-%dT%H}")))
    count, errors, buckets = _totals(rows)
    queues = _queues(db, now)
    rate = _rate(errors, count)
    status = _status(db, now, queues, rate, errors, count)
    worst = next((s for s in ("down", "warn") if any(i["state"] == s for i in status)), "ok")
    return {"checked_at": now.isoformat(), "overall": worst, "status": status, "slow_ms": SLOW_MS,
            "day": {"requests": count, "errors": errors, "error_rate": rate,
                    "p95_ms": metrics.percentile(buckets, 0.95) if count >= MIN_REQUESTS else None},
            "slowest": _slowest(rows), "queues": queues, "features": _features(db, now)}


def close_weeks(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily job: once a feature's week is over, keep its ranges, delete the member hashes; drop old request rows."""
    now = now or utcnow()
    F, U = metrics.FeatureSwitch, metrics.FeatureUser
    closed = 0
    for row in db.scalars(select(F).where(F.channel != "off", F.switched_at <= now - metrics.WINDOW)).all():
        if row.summary is not None:  # checked here: a JSON column stores "no value" as JSON null, not SQL NULL
            continue
        row.summary = week_numbers(db, row, now)
        db.execute(delete(U).where(U.switch_id == row.id).execution_options(synchronize_session=False))
        closed += 1
    old = metrics.purge(db, now)
    db.flush()
    return {"closed": closed, "rows_deleted": old}
