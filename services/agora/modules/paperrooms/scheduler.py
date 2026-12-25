"""Automatic meeting times and the `schedule_due_sessions` job (agora/jobs.py REGISTRY, every 15 minutes)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, tzinfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict
from agora.core.models import Group
from agora.jobs import each_item

from . import sessions
from .clubs import club_for_organiser, lock_club, pick_paper
from .models import ClubPaper, ClubSession, JournalClub
from .sessions import REMINDERS
from .slots import add_interval, aware, in_waking_hours, pick_slot, suggest, zone_or_none  # noqa: F401  (used by callers)

SCHEDULE_LEAD = timedelta(days=7)
LEAD = timedelta(hours=1)


def member_zone(db: Session, user_id: str) -> tzinfo:
    """The time zone in the member's profile, or UTC."""
    from agora.modules.profile.api import get_profile

    return zone_or_none((get_profile(db, user_id) or {}).get("timezone")) or UTC


def _first(db: Session, club_id: str, *where: object, latest: bool = True) -> ClubSession | None:
    order = ClubSession.start_at.desc() if latest else ClubSession.start_at
    return db.execute(select(ClubSession).where(ClubSession.club_id == club_id, *where).order_by(order).limit(1)).scalar_one_or_none()


def next_base(db: Session, club: JournalClub, now: datetime, skip_cancelled: bool = False) -> tuple[datetime, bool]:
    """(from when to look for the next meeting, whether it follows an earlier one).

    The rhythm counts from the time an organiser last chose (otherwise from the first automatic meeting), never from the
    last automatic one: fairness moves each of those a little, and the club would wander from Monday to Wednesday.
    Intervals a paused club missed are skipped. So are, for the job (`skip_cancelled`), those in which a meeting was
    cancelled: "not this week" must not bring up another date in the same week."""
    held = ClubSession.status != "cancelled"
    last = _first(db, club.id, held)
    if last is None and skip_cancelled:
        last = _first(db, club.id)
    if last is None:
        return max(aware(club.start_after) if club.start_after else now, now + LEAD), False
    anchor = _first(db, club.id, held, ClubSession.chosen_by == "organiser") or _first(db, club.id, held, latest=False) or last
    zone = zone_or_none(club.timezone) or UTC

    def nth(k: int) -> datetime:
        return add_interval(aware(anchor.start_at), club.cadence, zone, k)

    k = 0
    while nth(k + 1) <= aware(last.start_at) and k < 6000:
        k += 1
    first = aware(last.start_at) + (nth(k + 1) - nth(k)) / 2  # two meetings are at least half an interval apart
    cancelled = [aware(t) for t in db.execute(select(ClubSession.start_at).where(
        ClubSession.club_id == club.id, ClubSession.status == "cancelled", ClubSession.start_at > last.start_at)).scalars()
    ] if skip_cancelled else []
    for i in range(k + 1, k + 600):  # over ten years of weeks
        base, end = nth(i), nth(i + 1)
        if base >= now + LEAD and not any(base <= t < end for t in cancelled):
            return max(base, first), True
    return now + LEAD, False


def schedule_next(db: Session, club: JournalClub, now: datetime, by_job: bool = False) -> ClubSession | None:
    """Pick the fairest time in the window and create the meeting. Call with the club locked."""
    ids = sessions.attendees(db, club)
    if not ids:
        return None
    base, follows = next_base(db, club, now, skip_cancelled=by_job)
    zones = {u: member_zone(db, u) for u in ids}
    start, _fit, _missed = pick_slot(zones, base, club.window_days, club.duration_min, club.wake_start, club.wake_end,
                                     {k: int(v) for k, v in (club.burden or {}).items()}, weekdays_first=not follows)
    return sessions.create(db, club, start, now, "auto")


def schedule_now(db: Session, club_id: str, user_id: str) -> ClubSession | None:
    """An organiser asks for a fair time now. One automatic meeting at a time: a second tap does not add another."""
    club = club_for_organiser(db, club_id, user_id)
    if sessions.upcoming(db, club.id):
        raise Conflict("The next meeting is already set. Move or cancel it instead.")
    sessions._limit(db, user_id)
    return schedule_next(db, club, datetime.now(UTC))


def suggestions(db: Session, club: JournalClub, viewer_id: str) -> list[dict]:
    """Times that suit the most people: how many, and whether they suit the viewer. Never who cannot make it."""
    ids = sessions.attendees(db, club)
    base, _ = next_base(db, club, datetime.now(UTC))
    zones = {u: member_zone(db, u) for u in ids}
    if not zones:
        return []
    found = suggest(zones, base, max(club.window_days, 5), club.duration_min, club.wake_start, club.wake_end,
                    {k: int(v) for k, v in (club.burden or {}).items()})
    return [{"start_at": s.start.isoformat(), "suits": len(s.fit), "people": len(ids), "suits_me": viewer_id in s.fit}
            for s in found]


def _send_reminders(db: Session, club: JournalClub, sess: ClubSession, now: datetime) -> int:
    start, sent = aware(sess.start_at), 0
    for label, delta in REMINDERS:
        if label in (sess.reminders or []) or not (start - delta <= now < start):
            continue
        if sess.paper_id is None and (paper := pick_paper(db, club.id)) is not None:  # suggested since it was planned
            paper.status, sess.paper_id = "chosen", paper.id
        sent += sessions._tell(db, club, sess, sessions.attendees(db, club), "club_session_reminder", "starts")
        sess.reminders = [*(sess.reminders or []), label]
        if label == "1h" and "24h" not in sess.reminders:  # a 1h reminder implies the 24h one is moot
            sess.reminders = [*sess.reminders, "24h"]
        break
    return sent


def schedule_due_sessions(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: close finished meetings, send reminders, plan the next meeting of clubs with automatic times. Idempotent;
    one club per transaction, locked, so an organiser changing it at the same moment is not overwritten."""
    now = aware(now or datetime.now(UTC))
    out = {"scheduled": 0, "reminders": 0, "closed": 0}
    soon = now + max(d for _, d in REMINDERS) + timedelta(minutes=1)
    due = set(db.execute(select(ClubSession.club_id).where(ClubSession.status == "scheduled", ClubSession.start_at <= soon)
                         ).scalars())
    planned = select(ClubSession.club_id).where(ClubSession.status == "scheduled", ClubSession.start_at > soon)
    due |= set(db.execute(select(JournalClub.id).join(Group, Group.id == JournalClub.group_id).where(
        JournalClub.active.is_(True), JournalClub.auto_schedule.is_(True), Group.status != "archived",
        JournalClub.id.not_in(planned))).scalars())
    for club_id in sorted(due):
        with each_item(db, "journal club"):
            for k, n in _tend(db, club_id, now).items():
                out[k] += n
    return out


def _tend(db: Session, club_id: str, now: datetime) -> dict[str, int]:
    out = {"scheduled": 0, "reminders": 0, "closed": 0}
    club = db.get(JournalClub, club_id)
    if club is None:
        return out
    lock_club(db, club)
    group = db.get(Group, club.group_id)
    live = club.active and group is not None and group.status != "archived"
    waiting = False
    for s in sessions.upcoming(db, club.id):
        if aware(s.end_at) <= now:
            s.status = "done"
            paper = db.get(ClubPaper, s.paper_id) if s.paper_id else None
            if paper:
                paper.status = "done"
            out["closed"] += 1
        else:
            waiting = True
            if live:
                out["reminders"] += _send_reminders(db, club, s, now)
    if live and club.auto_schedule and not waiting:
        base, _ = next_base(db, club, now, skip_cancelled=True)
        if base - now <= SCHEDULE_LEAD and schedule_next(db, club, now, by_job=True):
            out["scheduled"] += 1
    return out
