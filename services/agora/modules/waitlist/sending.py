"""How many confirmation e-mails may leave, and what the form says about it (README, "Sending limits").

The form can be pointed at strangers' addresses, so the limits per network and per address are not enough: one overall
budget caps what the sending domain can emit, whoever asks and however many workers run.

- Budgets: `AGORA_WAITLIST_CONFIRMATIONS_PER_HOUR` and `_PER_DAY` (UTC clock hour and day). A unit is taken with one
  conditional UPDATE per counter row (`value < budget`) in the transaction that claims the sign-up, so on Postgres two
  workers cannot take the same last unit. The day row is always locked before the hour row (no deadlock). A unit comes
  back only when the relay certainly did not get the message.
- Refusals: when `AGORA_WAITLIST_REFUSALS_PER_DAY` addresses were permanently refused today, sending stops until the
  next UTC day (many dead addresses is what an abused form looks like, and what ruins a sending domain).
- Staff can hold sending and start it again (counter `sending_held`, reason in the staff audit log).
- Sign-ups are kept in the queue meanwhile. The queue is bounded to what the budget can send in half the confirmation
  window, so every accepted sign-up still gets its message with at least half the window left; beyond that the form
  says it is full instead of accepting an address it could not write to.

State: normal | slowed (goes out later) | paused (nothing goes out right now) | full (not accepting).
Counter rows hold a name and a number: no address, no network.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from .config import WaitlistSettings, waitlist_settings
from .models import WaitlistCounter, WaitlistEntry
from .service import _ensure_counters, aware

HELD = "sending_held"
_DAY, _HOUR, _REFUSED = "mail_day:", "mail_hour:", "refused_day:"
KEEP_DAYS = 7  # how long the dated counter rows stay


def day_name(prefix: str, now: datetime) -> str:
    return f"{prefix}{now:%Y-%m-%d}"


def hour_name(now: datetime) -> str:
    return f"{_HOUR}{now:%Y-%m-%dT%H}"


def next_hour(now: datetime) -> datetime:
    return now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


def next_day(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


def _values(db: Session, *names: str) -> dict[str, int]:
    rows = db.execute(select(WaitlistCounter.name, WaitlistCounter.value).where(WaitlistCounter.name.in_(names))).all()
    return {n: 0 for n in names} | {n: int(v) for n, v in rows}


def _take(db: Session, name: str, budget: int) -> bool:
    n = db.execute(update(WaitlistCounter).where(WaitlistCounter.name == name, WaitlistCounter.value < budget)
                   .values(value=WaitlistCounter.value + 1).execution_options(synchronize_session=False)).rowcount
    return bool(n)


def _give_back(db: Session, name: str) -> None:
    db.execute(update(WaitlistCounter).where(WaitlistCounter.name == name, WaitlistCounter.value > 0)
               .values(value=WaitlistCounter.value - 1).execution_options(synchronize_session=False))


def reserve(db: Session, now: datetime, s: WaitlistSettings) -> bool:
    """Take one unit of today's and this hour's budget. False (and nothing taken) when either is used up."""
    day, hour = day_name(_DAY, now), hour_name(now)
    _ensure_counters(db, (day, hour))
    if not _take(db, day, max(0, s.confirmations_per_day)):
        return False
    if not _take(db, hour, max(0, s.confirmations_per_hour)):
        _give_back(db, day)
        return False
    return True


def refund(db: Session, now: datetime) -> None:
    """The message certainly did not reach the relay: the unit taken at `now` may be used again."""
    _give_back(db, day_name(_DAY, now))
    _give_back(db, hour_name(now))
    db.flush()


def note_refusal(db: Session, now: datetime) -> None:
    name = day_name(_REFUSED, now)
    _ensure_counters(db, (name,))
    db.execute(update(WaitlistCounter).where(WaitlistCounter.name == name)
               .values(value=WaitlistCounter.value + 1).execution_options(synchronize_session=False))
    db.flush()


def queue_limit(s: WaitlistSettings) -> int:
    """Most sign-ups that may wait for their message: what the budget sends in half the confirmation window."""
    per_day = min(max(0, s.confirmations_per_day), 24 * max(0, s.confirmations_per_hour))
    return max(1, per_day * max(1, s.pending_days) // 2)


def queued(db: Session) -> int:
    return int(db.scalar(select(func.count()).select_from(WaitlistEntry).where(
        WaitlistEntry.status == "pending", WaitlistEntry.confirmation_sent_at.is_(None))) or 0)


def blocked_until(db: Session, now: datetime, s: WaitlistSettings) -> tuple[str, datetime | None] | None:
    """Why nothing may be sent at `now` and until when (None = until staff act), or None when sending may go on."""
    v = _values(db, HELD, day_name(_DAY, now), hour_name(now), day_name(_REFUSED, now))
    if v[HELD]:
        return "held_by_staff", None
    if s.refusals_per_day > 0 and v[day_name(_REFUSED, now)] >= s.refusals_per_day:
        return "refusals", next_day(now)
    if v[day_name(_DAY, now)] >= s.confirmations_per_day:
        return "daily_budget", next_day(now)
    if v[hour_name(now)] >= s.confirmations_per_hour:
        return "hourly_budget", next_hour(now)
    return None


def state(db: Session, now: datetime | None = None, s: WaitlistSettings | None = None) -> dict[str, Any]:
    """The one answer to "are confirmations going out?", for the form and for staff."""
    from .jobs import next_attempt_at

    now, s = now or utcnow(), s or waitlist_settings()
    waiting, limit = queued(db), queue_limit(s)
    names = (day_name(_DAY, now), hour_name(now), day_name(_REFUSED, now))
    used = _values(db, *names)
    block = blocked_until(db, now, s)
    retry = next_attempt_at(db)
    name, reason, until = "normal", None, None
    if block:
        reason, until = block
        name = "slowed" if reason == "hourly_budget" else "paused"
    elif retry is not None and retry > now:
        name, reason, until = "slowed", "relay_trouble", retry
    elif waiting > min(s.confirmations_per_day - used[names[0]], s.confirmations_per_hour - used[names[1]]):
        name, reason = "slowed", "long_queue"
    going_out = name  # for a sign-up that was accepted, even the one that filled the queue
    if waiting >= limit:
        name = "full"
        reason = reason or "long_queue"
    oldest = db.scalar(select(func.min(WaitlistEntry.created_at)).where(
        WaitlistEntry.status == "pending", WaitlistEntry.confirmation_sent_at.is_(None)))
    return {"state": name, "going_out": going_out, "reason": reason, "until": until.isoformat() if until else None,
            "queued": waiting, "queue_limit": limit,
            "oldest_queued_at": (aware(oldest) or oldest).isoformat() if oldest else None,
            "sent_today": used[names[0]], "daily_budget": s.confirmations_per_day,
            "sent_this_hour": used[names[1]], "hourly_budget": s.confirmations_per_hour,
            "refused_today": used[names[2]], "refusals_limit": s.refusals_per_day}


def set_held(db: Session, held: bool) -> None:
    _ensure_counters(db, (HELD,))
    db.execute(update(WaitlistCounter).where(WaitlistCounter.name == HELD).values(value=int(held), updated_at=utcnow())
               .execution_options(synchronize_session=False))
    db.flush()


def purge_old_counters(db: Session, now: datetime) -> int:
    """Dated rows older than KEEP_DAYS. Compared here, not in SQL: text order depends on the database's collation."""
    cutoff = f"{now - timedelta(days=KEEP_DAYS):%Y-%m-%d}"
    names = [n for n in db.scalars(select(WaitlistCounter.name).where(WaitlistCounter.name.contains(":")))
             if n.startswith((_DAY, _HOUR, _REFUSED)) and n.split(":", 1)[1][:10] < cutoff]
    if names:
        db.execute(delete(WaitlistCounter).where(WaitlistCounter.name.in_(names))
                   .execution_options(synchronize_session=False))
        db.flush()
    return len(names)
