"""What the staff "Launch" page shows: the stored figures as ranges, the CSV export, and the health of the service."""
from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.ids import utcnow

from . import outbox_admin
from .launch import COHORT, DAILY, RETURN_DAYS, RETURNS, STEP, _ask, aware
from .models import LaunchCount

CRASH_DAYS = 7
LABELS = {"confirmed": "Confirmed on the waitlist", "invited": "Invited", "joined": "Joined", "onboarded": "Finished onboarding",
          "suggestion": "Used a suggestion", "sent": "Sent a connect request", "accepted": "Had a request accepted",
          "posted": "Posted or answered", "week1": "Came back in week 1", "week2": "Came back in week 2"}
STEPS = (*DAILY, *RETURNS)


def people(low: int) -> str:
    return f"fewer than {STEP}" if low < STEP else f"{low} to {low + STEP - 1}"


def _cell(low: int | None) -> dict[str, Any] | None:
    return None if low is None else {"low": low, "text": people(low)}


def figures(db: Session) -> dict[str, Any]:
    rows = list(db.scalars(select(LaunchCount)))
    run = next((r for r in rows if r.scope == "run"), None)
    by = {(r.scope, r.bucket, r.metric): r.low for r in rows}

    def table(scope: str, metrics: tuple[str, ...]) -> list[dict[str, Any]]:
        buckets = sorted({r.bucket for r in rows if r.scope == scope}, reverse=True)
        return [{"start": b, "steps": {m: _cell(by.get((scope, b, m))) for m in metrics}} for b in buckets]

    return {"last_day": run.bucket if run else None, "counted_at": aware(run.created_at).isoformat() if run else None,
            "return_days": RETURN_DAYS,
            "steps": [{"key": k, "label": LABELS[k], "people": _cell(by.get(("total", "", k), 0)),
                       "of": _cell(by.get(("total", "", f"{k}_base"), 0)) if k in RETURNS else None} for k in STEPS] if run else [],
            "median_hours": by.get(("total", "", "median_hours")),
            "days": table("day", DAILY), "cohorts": table("cohort", COHORT)}


def export_csv(db: Session) -> str:
    """The same ranges the page shows, one figure per line. Fixed words, dates and numbers only."""
    f = figures(db)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["table", "starting", "step", "people", "out_of"])
    for s in f["steps"]:
        w.writerow(["total", "", s["label"], s["people"]["text"], s["of"]["text"] if s["of"] else ""])
    for name, rows in (("day", f["days"]), ("invite week", f["cohorts"])):
        for row in rows:
            for k, cell in row["steps"].items():
                w.writerow([name, row["start"], LABELS[k], cell["text"] if cell else "too early", ""])
    hours = f["median_hours"]
    w.writerow(["median hours from joining to the first accepted request", "", "",
                hours if hours is not None else f"fewer than {STEP} people", ""])
    return buf.getvalue()


def _oldest(*times: Any) -> str | None:
    """The earliest of some times (datetimes or ISO text), as ISO text."""
    known = [aware(datetime.fromisoformat(t) if isinstance(t, str) else t) for t in times if t is not None]
    return min(known).isoformat() if known else None


def health(db: Session, now: datetime | None = None) -> dict[str, Any]:
    """Live, from the sources the other staff screens use. These count problems, not what members did, and staff see the
    same numbers there, so they are exact."""
    from agora.modules.account import api as account
    from agora.modules.moderation import api as moderation
    from agora.modules.notifications import api as notifications
    from agora.modules.support import api as support
    from agora.modules.waitlist import api as waitlist

    now = now or utcnow()
    none = {"count": 0, "oldest_at": None}
    setup = _ask(lambda: account.setup_failures(db), none)
    mail = _ask(lambda: notifications.mail_health(db), {"relay": "none", "retrying": 0, "oldest_retrying_at": None, "failed_7d": 0})
    invites = _ask(lambda: waitlist.undelivered_invites(db), none)
    desk = _ask(lambda: support.waiting(db), {})
    reports = _ask(lambda: moderation.waiting(db), {})
    dead = outbox_admin.dead_counts(db)
    stats = events.outbox_stats(db, now)
    dead_events = int(stats["counts"].get("dead", 0))
    event_at = datetime.fromtimestamp(now.timestamp() - stats["oldest_dead_s"], UTC) if stats["oldest_dead_s"] is not None else None

    def item(key: str, count: int, oldest: Any = None) -> dict[str, Any]:
        return {"key": key, "count": int(count), "oldest_at": _oldest(oldest) if count else None}

    def part(source: dict, name: str, key: str) -> dict[str, Any]:
        row = source.get(name, none)
        return item(key, row["count"], row["oldest_at"])

    return {"checked_at": now.isoformat(), "mail_relay": mail["relay"], "crash_days": CRASH_DAYS, "items": [
        item("setup_failed", setup["count"], setup["oldest_at"]),
        item("mail_waiting", mail["retrying"], mail["oldest_retrying_at"]),
        item("mail_failed", mail["failed_7d"]),
        item("invites_undelivered", invites["count"], invites["oldest_at"]),
        part(desk, "replies_failed", "replies_failed"),
        item("deliveries_dead", sum(k["dead"] for k in dead) + dead_events, _oldest(*(k["oldest_at"] for k in dead), event_at)),
        item("page_errors", _ask(lambda: support.crashes_in_days(db, CRASH_DAYS), 0)),
        part(reports, "reports", "reports"), part(reports, "appeals", "appeals"), part(desk, "tickets", "tickets"),
        part(desk, "privacy", "privacy"), part(desk, "feedback", "feedback")]}


def file_name(last_day: str | None) -> str:
    return f"agora-launch-{date.fromisoformat(last_day).isoformat() if last_day else 'empty'}.csv"
