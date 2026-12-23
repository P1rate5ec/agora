"""The anonymous figures behind the staff "Launch" page: does the closed alpha work? (README "Launch figures")

A job counts, once a day, records Agora already keeps for other reasons, and writes the results to
`staffaudit_launch_counts`. Nothing is recorded about anybody for this page, and no member id leaves this file.

The small-number rule is applied here, before anything is stored: every number of people is rounded down to a step of
five (`low_of`). "0" reads "fewer than 5" (nobody included), "20" reads "20 to 24". Because the large numbers are ranges
too, taking a part from a total, one day from the next, or one week from all weeks gives a range as well and never the
size of a small group. Hiding only the small cells would not do that: 21 joined minus 19 who finished is 2 people.

Everything is counted afresh from the records of people who are members today, so someone who deleted their account is
gone from every figure at the next run. The exception is the daily number of confirmed waitlist addresses: those rows
are deleted when the person joins, so a day keeps the highest range it had."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, time, timedelta
from statistics import median
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.ids import new_id, utcnow
from agora.core.release_gate import FeatureUnavailable

from .models import LaunchCount

STEP = 5
DAYS = 28  # days shown one by one
COHORT_WEEKS = 12
RETURN_DAYS = 90  # "came back" looks at people who joined this recently (older read marks of notifications are deleted)
DAILY = ("confirmed", "invited", "joined", "onboarded", "suggestion", "sent", "accepted", "posted")
RETURNS = {"week1": (timedelta(days=1), timedelta(days=7)), "week2": (timedelta(days=7), timedelta(days=14))}
COHORT = ("invited", "joined", "onboarded", "suggestion", "sent", "accepted", "posted", "week1", "week2")
Times = Iterable[tuple[str, datetime]]
Key = tuple[str, str, str]


def low_of(n: int) -> int:
    """The small-number rule: the only form in which a number of people is stored or shown."""
    return n // STEP * STEP


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _ask(fn: Callable[[], Any], default: Any) -> Any:
    """What another module says; `default` while that module is switched off in this release."""
    try:
        return fn()
    except (ImportError, FeatureUnavailable):
        return default


def _first(times: Times, members: dict[str, datetime], end: datetime) -> dict[str, datetime]:
    """{member: the first time}, for people who are members today and up to the end of the last full day."""
    out: dict[str, datetime] = {}
    for uid, at in times:
        at = aware(at)
        if uid in members and at < end and (uid not in out or at < out[uid]):
            out[uid] = at
    return out


def _returned(active: Times, joined: dict[str, datetime]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {k: set() for k in RETURNS}
    for uid, at in active:
        if uid in joined:
            after = aware(at) - joined[uid]
            for k, (start, stop) in RETURNS.items():
                if start <= after < stop:
                    out[k].add(uid)
    return out


def _median_hours(joined: dict[str, datetime], accepted: dict[str, datetime]) -> int | None:
    """Hours from joining to the first accepted request; None for fewer than five people. Whole hours up to two days,
    whole days after that, so it is not the exact time of the one person in the middle."""
    waits = [(at - joined[uid]).total_seconds() / 3600 for uid, at in accepted.items() if at >= joined[uid]]
    if len(waits) < STEP:
        return None
    m = median(waits)
    return round(m) if m < 48 else round(m / 24) * 24


def compute(db: Session, now: datetime) -> dict[Key, int]:
    """Every figure, up to the end of the last full UTC day before `now`."""
    from agora.modules.account import api as account
    from agora.modules.feed import api as feed
    from agora.modules.matching import api as matching
    from agora.modules.notifications import api as notifications
    from agora.modules.profile import api as profile
    from agora.modules.questions import api as questions
    from agora.modules.requests import api as requests
    from agora.modules.waitlist import api as waitlist

    end = datetime.combine(now.astimezone(UTC).date(), time(), UTC)
    joined = {u: aware(at) for u, at in _ask(lambda: account.members_joined(db), {}).items() if aware(at) < end}
    invites = [(aware(made), uid, left) for made, uid, left in _ask(lambda: waitlist.invites_sent(db), []) if aware(made) < end]
    confirmed = [at for at in map(aware, _ask(lambda: waitlist.confirmed_times(db), [])) if at < end]
    requests_ = _ask(lambda: requests.request_times(db), {"sent": [], "accepted": [], "answered": []})
    suggestion = _ask(lambda: matching.suggestion_times(db), [])
    written = [*_ask(lambda: questions.writing_times(db), []), *_ask(lambda: feed.posting_times(db), [])]
    reading = _ask(lambda: notifications.reading_times(db), [])

    first = {"onboarded": _first(_ask(lambda: profile.onboarding_finished(db), {}).items(), joined, end),
             "suggestion": _first(suggestion, joined, end), "sent": _first(requests_["sent"], joined, end),
             "accepted": _first(requests_["accepted"], joined, end), "posted": _first(written, joined, end)}
    active = [x for x in (*suggestion, *requests_["sent"], *requests_["answered"], *written, *reading) if aware(x[1]) < end]
    back = _returned(active, joined)

    # Someone who joined with an e-mailed invite is no longer on the waitlist, but had confirmed.
    counts: dict[Key, int] = {
        ("total", "", "confirmed"): len(confirmed) + sum(1 for _, uid, left in invites if left and uid in joined),
        ("total", "", "invited"): len(invites), ("total", "", "joined"): len(joined),
        **{("total", "", k): len(v) for k, v in first.items()}}
    for k, (_, stop) in RETURNS.items():
        base = {u for u, at in joined.items() if at + stop <= end and at >= end - timedelta(days=RETURN_DAYS)}
        counts[("total", "", f"{k}_base")] = len(base)
        counts[("total", "", k)] = len(base & back[k])

    days = [(end - timedelta(days=i)).date().isoformat() for i in range(1, DAYS + 1)]
    counts |= {("day", d, m): 0 for d in days for m in DAILY}
    dated = {"confirmed": confirmed, "invited": [made for made, _, _ in invites], "joined": joined.values(),
             **{k: v.values() for k, v in first.items()}}
    for m, times in dated.items():
        for at in times:
            key = ("day", at.astimezone(UTC).date().isoformat(), m)
            if key in counts:
                counts[key] += 1

    this_week = monday((end - timedelta(days=1)).date())
    groups: dict[date, list[str | None]] = {}
    for made, uid, _ in invites:
        week = monday(made.astimezone(UTC).date())
        if week > this_week - timedelta(weeks=COHORT_WEEKS):
            groups.setdefault(week, []).append(uid)
    for week, users in groups.items():
        people = {u for u in users if u in joined}
        reached = {"invited": len(users), "joined": len(people), **{k: len(people & v.keys()) for k, v in first.items()}}
        for k, (_, stop) in RETURNS.items():  # left out until someone who joined on the week's last day could be back
            if datetime.combine(week + timedelta(days=7), time(), UTC) + stop <= end:
                reached[k] = len(people & back[k])
        counts |= {("cohort", week.isoformat(), k): n for k, n in reached.items()}

    out = {key: low_of(n) for key, n in counts.items()}
    hours = _median_hours(joined, first["accepted"])
    if hours is not None:
        out[("total", "", "median_hours")] = hours
    return out


def last_day(db: Session) -> str | None:
    """The last day the stored figures cover, None before the first run."""
    return db.scalar(select(LaunchCount.bucket).where(LaunchCount.scope == "run"))


def refresh(db: Session, now: datetime | None = None) -> dict[str, Any]:
    """Job (hourly, works once a day): count again up to yesterday and replace all figures."""
    now = now or utcnow()
    day = (now.astimezone(UTC).date() - timedelta(days=1)).isoformat()
    if last_day(db) == day:
        return {"day": day, "counted": False}
    figures = compute(db, now)
    C = LaunchCount
    for bucket, low in db.execute(select(C.bucket, C.low).where(C.scope == "day", C.metric == "confirmed")).all():
        key = ("day", bucket, "confirmed")
        if key in figures:
            figures[key] = max(figures[key], low)
    db.execute(delete(C).execution_options(synchronize_session=False))
    figures[("run", day, "run")] = 0
    db.add_all(C(id=new_id(), scope=s, bucket=b, metric=m, low=low) for (s, b, m), low in figures.items())
    db.flush()
    return {"day": day, "counted": True}
