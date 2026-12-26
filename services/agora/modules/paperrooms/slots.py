"""Times for a journal club: pure date arithmetic, no database. Everything is stored in UTC; waking hours and
"every week at 10:00" are read in local time, so a clock change never moves a meeting for the club's own time zone."""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SLOT_MIN = 30


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def zone_or_none(name: str | None) -> ZoneInfo | None:
    try:
        return ZoneInfo(str(name)) if name else None
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


def add_interval(dt: datetime, cadence: str, zone: tzinfo = UTC, times: int = 1) -> datetime:
    """The same clock time in `zone` `times` weeks, fortnights or months later, in UTC. A clock time that does not exist
    that day (spring change) becomes the hour after it; a 31st is the last day of a shorter month. Count from the first
    meeting rather than from the last one, or the 31st stays the 28th after February."""
    local = aware(dt).astimezone(zone)
    if cadence == "weekly":
        local += timedelta(days=7 * times)
    elif cadence == "biweekly":
        local += timedelta(days=14 * times)
    else:
        years, month0 = divmod(local.month - 1 + times, 12)
        year, month = local.year + years, month0 + 1
        local = local.replace(year=year, month=month, day=min(local.day, calendar.monthrange(year, month)[1]))
    return local.astimezone(UTC)


def in_waking_hours(slot: datetime, minutes: int, zone: tzinfo, wake_start: float, wake_end: float) -> bool:
    """True if the whole session [slot, slot+minutes) falls inside waking hours on one local day (DST-safe). A
    session that ends at midnight ends at hour 24 of its own day."""
    ls = aware(slot).astimezone(zone)
    le = (aware(slot) + timedelta(minutes=minutes)).astimezone(zone)
    start_h, end_h = ls.hour + ls.minute / 60, le.hour + le.minute / 60
    if ls.date() != le.date():
        if end_h != 0 or le.date() - ls.date() != timedelta(days=1):
            return False
        end_h = 24.0
    return start_h >= wake_start and end_h <= wake_end


@dataclass(frozen=True)
class Slot:
    start: datetime
    fit: list[str]
    missed: list[str]
    score: tuple[float, float]


def _grid(window_start: datetime, days: int) -> list[datetime]:
    start = aware(window_start).astimezone(UTC).replace(second=0, microsecond=0)
    if start < aware(window_start):
        start += timedelta(minutes=1)
    if start.minute % 5:  # an odd minute comes from "now", not from a time somebody chose
        start += timedelta(minutes=(-start.minute) % SLOT_MIN)
    return [start + timedelta(minutes=SLOT_MIN * i) for i in range(days * 24 * 60 // SLOT_MIN)]


def slots(zones: dict[str, tzinfo], window_start: datetime, window_days: int, minutes: int, wake_start: float,
          wake_end: float, burden: dict[str, int], weekdays_first: bool = False) -> list[Slot]:
    """Every candidate time with its score: weighted attendance (weight 1 + times previously left out, so the
    burden of an awkward hour rotates); then, for a club's first meeting, how many people it finds on a weekday."""
    out = []
    for start in _grid(window_start, window_days):
        fit = [u for u, z in zones.items() if in_waking_hours(start, minutes, z, wake_start, wake_end)]
        weekday = sum(1 for u in fit if start.astimezone(zones[u]).weekday() < 5) if weekdays_first else 0
        out.append(Slot(start, fit, [u for u in zones if u not in set(fit)],
                        (float(sum(1 + burden.get(u, 0) for u in fit)), float(weekday))))
    return out


def pick_slot(zones: dict[str, tzinfo], window_start: datetime, window_days: int, minutes: int, wake_start: float,
              wake_end: float, burden: dict[str, int], weekdays_first: bool = False,
              ) -> tuple[datetime, list[str], list[str]]:
    """The best slot; the earliest wins ties."""
    best = max(slots(zones, window_start, window_days, minutes, wake_start, wake_end, burden, weekdays_first),
               key=lambda s: (s.score, -s.start.timestamp()))
    return best.start, best.fit, best.missed


def suggest(zones: dict[str, tzinfo], window_start: datetime, window_days: int, minutes: int, wake_start: float,
            wake_end: float, burden: dict[str, int], count: int = 4) -> list[Slot]:
    """The best time of each day (in UTC days), best days first."""
    by_day: dict[str, Slot] = {}
    for s in slots(zones, window_start, window_days, minutes, wake_start, wake_end, burden, True):
        day = s.start.date().isoformat()
        if day not in by_day or s.score > by_day[day].score:
            by_day[day] = s
    ranked = sorted((s for s in by_day.values() if s.fit), key=lambda s: (-s.score[0], -s.score[1], s.start))
    return ranked[:count]
