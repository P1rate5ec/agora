"""Journal club meetings. An organiser sets the time (`set_meeting`), moves it, changes the paper or cancels; the
scheduler (scheduler.py) does the same through `create` for clubs that asked for automatic times. Every member sees
the time, what it was chosen for and whether it falls in their own waking hours."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import new_id, utcnow
from agora.core.notify import notify

from . import meeting, slots
from .clubs import club_for_organiser, get_club_for_member, pick_paper
from .models import ClubPaper, ClubSession, JournalClub, MemberPref
from .slots import aware
from .text import chat_line

MAX_UPCOMING = 12
MIN_LEAD = timedelta(minutes=5)
MAX_AHEAD = timedelta(days=366)
REMINDERS = (("24h", timedelta(hours=24)), ("1h", timedelta(hours=1)))
MUTE = "mute_reminders"


def attendees(db: Session, club: JournalClub) -> list[str]:
    """People to plan for and to tell: human members whose account is open."""
    from agora.modules.moderation import api as mod

    ids = groups.member_ids(db, club.group_id, humans_only=True)
    ok = mod.reachable_ids(db, ids)
    return [i for i in ids if i in ok]


def listening(db: Session, club: JournalClub, ids: Iterable[str]) -> list[str]:
    muted = set(db.execute(select(MemberPref.user_id).where(MemberPref.kind == MUTE, MemberPref.ref_id == club.id)).scalars())
    return [i for i in ids if i not in muted]


def upcoming(db: Session, club_id: str) -> list[ClubSession]:
    return list(db.execute(select(ClubSession).where(ClubSession.club_id == club_id, ClubSession.status == "scheduled")
                           .order_by(ClubSession.start_at)).scalars())


def _bear(club: JournalClub, missed: Iterable[str], by: int) -> None:
    """Remember who a meeting leaves outside waking hours, so automatic times favour them next (+1), or forget it
    when the meeting is moved or cancelled (-1)."""
    burden = {k: int(v) for k, v in (club.burden or {}).items()}
    for u in missed:
        burden[u] = max(0, burden.get(u, 0) + by)
    club.burden = {k: v for k, v in burden.items() if v}


def _fits(db: Session, club: JournalClub, ids: list[str], start: datetime) -> tuple[list[str], list[str]]:
    from .scheduler import member_zone

    fit = [u for u in ids if slots.in_waking_hours(start, club.duration_min, member_zone(db, u), club.wake_start,
                                                   club.wake_end)]
    return fit, [u for u in ids if u not in set(fit)]


def _check_time(db: Session, club: JournalClub, start: datetime, now: datetime, ignore: str = "") -> None:
    if start < now + MIN_LEAD:
        raise BadRequest("Pick a time in the future.")
    if start > now + MAX_AHEAD:
        raise BadRequest("Pick a time within the next year.")
    end = start + timedelta(minutes=club.duration_min)
    for s in upcoming(db, club.id):
        if s.id != ignore and aware(s.start_at) < end and start < aware(s.end_at):
            raise Conflict("The club already has a meeting at that time.")


def create(db: Session, club: JournalClub, start: datetime, now: datetime, chosen_by: str,
           paper: ClubPaper | None = None) -> ClubSession:
    """Call with the club locked."""
    ids = attendees(db, club)
    fit, missed = _fits(db, club, ids, start)
    _bear(club, missed, 1)
    paper = paper or pick_paper(db, club.id)
    if paper:
        paper.status = "chosen"
    sid = new_id()
    sess = ClubSession(id=sid, club_id=club.id, group_id=club.group_id, start_at=start,
                       end_at=start + timedelta(minutes=club.duration_min), jitsi_url=meeting.link(sid), status="scheduled",
                       paper_id=paper.id if paper else None, fit_user_ids=fit, missed_user_ids=missed, chosen_by=chosen_by,
                       reminders=[lb for lb, d in REMINDERS if start - d <= now])  # already inside the window: no echo
    db.add(sess)
    db.flush()
    about = f"Paper: {chat_line(paper.title, 300)} {paper.url}" if paper else "No paper yet: suggest one and vote."
    groups.post_to_group(db, club.group_id, f"**{chat_line(club.name, 200)}: next meeting** {_utc(start)}\n{about}\n"
                         f"Join the call: {meeting.link(sid)}", topic="Journal club")
    _tell(db, club, sess, ids, "club_session_scheduled", "next meeting")
    return sess


def _utc(start: datetime) -> str:
    return aware(start).strftime("%a %d %b %Y, %H:%M UTC")


def _tell(db: Session, club: JournalClub, sess: ClubSession, ids: list[str], kind: str, what: str) -> int:
    """Each person in their own local time. The body stays empty: which paper a group reads is not for a lock screen."""
    from .scheduler import member_zone

    told = listening(db, club, ids)
    for u in told:
        local = aware(sess.start_at).astimezone(member_zone(db, u)).strftime("%a %d %b %H:%M %Z")
        notify(db, u, kind, f"{club.name}: {what} {local}", "",
               {"club_id": club.id, "session_id": sess.id, "link": f"/paper-rooms/clubs/{club.id}"})
    return len(told)


def set_meeting(db: Session, club_id: str, user_id: str, start: datetime, paper_id: str | None = None,
                now: datetime | None = None) -> ClubSession:
    """An organiser picks the time (and optionally the paper; otherwise the one with the most votes)."""
    now, start = now or utcnow(), aware(start).replace(second=0, microsecond=0)
    club = club_for_organiser(db, club_id, user_id)
    _limit(db, user_id)
    _check_time(db, club, start, now)
    if len(upcoming(db, club.id)) >= MAX_UPCOMING:
        raise Conflict("Many meetings are planned already. Hold or cancel one first.")
    return create(db, club, start, now, "organiser", _queued(db, club, paper_id) if paper_id else None)


def _limit(db: Session, user_id: str) -> None:
    from .service import limit

    limit(db, user_id, "meeting", 30, 86400, "You changed many meetings today. Please try again tomorrow.")


def _queued(db: Session, club: JournalClub, paper_id: str) -> ClubPaper:
    paper = db.get(ClubPaper, paper_id)
    if paper is None or paper.club_id != club.id or paper.status != "queued":
        raise BadRequest("Pick a paper from the club's reading list.")
    return paper


def _mine_to_change(db: Session, session_id: str, user_id: str) -> tuple[ClubSession, JournalClub]:
    sess = db.get(ClubSession, session_id)
    if sess is None:
        raise NotFound("meeting not found")
    try:
        get_club_for_member(db, sess.club_id, user_id)
    except NotFound as exc:
        raise NotFound("meeting not found") from exc
    club = club_for_organiser(db, sess.club_id, user_id)
    db.refresh(sess)
    if sess.status != "scheduled" or aware(sess.end_at) <= utcnow():
        raise Conflict("This meeting is over or was cancelled.")
    return sess, club


def change_meeting(db: Session, session_id: str, user_id: str, start: datetime | None = None,
                   paper_id: str | None = None) -> ClubSession:
    sess, club = _mine_to_change(db, session_id, user_id)
    now = utcnow()
    if paper_id and paper_id != sess.paper_id:
        new = _queued(db, club, paper_id)
        _give_back(db, sess)
        new.status, sess.paper_id = "chosen", new.id
    if start is not None:
        start = aware(start).replace(second=0, microsecond=0)
        if start != aware(sess.start_at):
            _limit(db, user_id)
            _check_time(db, club, start, now, ignore=sess.id)
            ids = attendees(db, club)
            _bear(club, sess.missed_user_ids or [], -1)
            sess.fit_user_ids, sess.missed_user_ids = _fits(db, club, ids, start)
            _bear(club, sess.missed_user_ids, 1)
            sess.start_at, sess.end_at = start, start + timedelta(minutes=club.duration_min)
            sess.chosen_by = "organiser"
            sess.reminders = [lb for lb, d in REMINDERS if start - d <= now]
            db.flush()
            groups.post_to_group(db, club.group_id, f"**{chat_line(club.name, 200)}: meeting moved** to {_utc(start)}",
                                 topic="Journal club")
            _tell(db, club, sess, ids, "club_session_moved", "moved to")
    db.flush()
    return sess


def _give_back(db: Session, sess: ClubSession) -> None:
    old = db.get(ClubPaper, sess.paper_id) if sess.paper_id else None
    if old is not None and old.status == "chosen":
        old.status = "queued"
    sess.paper_id = None


def _cancel(db: Session, club: JournalClub, sess: ClubSession) -> None:
    ids = attendees(db, club)
    sess.status = "cancelled"
    _bear(club, sess.missed_user_ids or [], -1)
    _give_back(db, sess)
    db.flush()
    groups.post_to_group(db, club.group_id, f"**{chat_line(club.name, 200)}: meeting cancelled** ({_utc(sess.start_at)})",
                         topic="Journal club")
    _tell(db, club, sess, ids, "club_session_cancelled", "cancelled, was")


def cancel_meeting(db: Session, session_id: str, user_id: str) -> ClubSession:
    sess, club = _mine_to_change(db, session_id, user_id)
    _limit(db, user_id)
    _cancel(db, club, sess)
    return sess


def cancel_upcoming(db: Session, club: JournalClub, by: str) -> None:
    for s in upcoming(db, club.id):
        if aware(s.start_at) > utcnow():
            _cancel(db, club, s)


def held_between(db: Session, since: datetime, now: datetime) -> int:
    return db.execute(select(func.count()).select_from(ClubSession).where(
        ClubSession.status == "done", ClubSession.end_at > since, ClubSession.end_at <= now)).scalar_one()
