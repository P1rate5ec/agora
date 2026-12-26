"""Journal clubs: creation, settings, the list of papers to read and votes. Meetings: sessions.py."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group

from .identifiers import parse_identifier
from .models import ClubPaper, ClubVote, JournalClub
from .resolver import manual_key, resolve_metadata, typed_metadata
from .slots import aware, zone_or_none
from .text import one_line

CADENCES = {"weekly", "biweekly", "monthly"}
MAX_QUEUE = 50
MAX_CLUBS = 10  # running clubs per group
SETTINGS = ("name", "cadence", "duration_min", "window_days", "wake_start", "wake_end", "start_after", "auto_schedule",
            "timezone")


def lock_club(db: Session, club: JournalClub) -> None:
    """Two organisers (or an organiser and the scheduler) decide one after the other."""
    if db.get_bind().dialect.name == "postgresql":
        db.flush()
        db.execute(select(JournalClub.id).where(JournalClub.id == club.id).with_for_update())
        db.refresh(club)


def _open_group(db: Session, group_id: str) -> None:
    group = db.get(Group, group_id)
    if group is None or group.status == "archived":
        raise Conflict("This group is archived.")


def _name(db: Session, raw: str) -> str:
    from agora.modules.moderation import api as mod

    name = one_line(raw, 200) or "Journal club"
    if not mod.check_text(name)[0]:
        raise BadRequest("Please choose another name.")
    return name


def _check(club: JournalClub) -> None:
    if club.cadence not in CADENCES:
        raise BadRequest("cadence must be weekly, biweekly or monthly")
    if not 15 <= club.duration_min <= 240:
        raise BadRequest("A meeting lasts between 15 minutes and 4 hours.")
    if not 1 <= club.window_days <= 14:
        raise BadRequest("window_days must be between 1 and 14")
    if not (0 <= club.wake_start < club.wake_end <= 24) or (club.wake_end - club.wake_start) * 60 < club.duration_min:
        raise BadRequest("The hours to choose from must be long enough for one meeting.")
    if zone_or_none(club.timezone) is None:
        raise BadRequest("We do not know that time zone.")
    if club.start_after is not None:
        club.start_after = aware(club.start_after)
        if club.start_after > utcnow() + timedelta(days=366):
            raise BadRequest("Start within the next year.")


def create_club(db: Session, user_id: str, group_id: str, name: str, cadence: str = "weekly", duration_min: int = 60,
                window_days: int = 3, wake_start: float = 8.0, wake_end: float = 21.0, start_after: datetime | None = None,
                auto_schedule: bool = False, timezone: str | None = None) -> JournalClub:
    from .scheduler import member_zone

    groups.require_group_admin(db, group_id, user_id)
    _open_group(db, group_id)
    from agora.modules.groups import api as gapi

    gapi.lock_group(db, group_id)
    running = db.execute(select(func.count()).select_from(JournalClub).where(
        JournalClub.group_id == group_id, JournalClub.active.is_(True))).scalar_one()
    if running >= MAX_CLUBS:
        raise Conflict("This group already has many journal clubs. End one first.")
    club = JournalClub(group_id=group_id, name=_name(db, name), created_by=user_id, cadence=cadence,
                       duration_min=duration_min, window_days=window_days, wake_start=wake_start, wake_end=wake_end,
                       start_after=start_after, burden={}, auto_schedule=auto_schedule, active=True,
                       timezone=timezone or str(member_zone(db, user_id)))
    _check(club)
    db.add(club)
    db.flush()
    return club


def get_club_for_member(db: Session, club_id: str, user_id: str) -> JournalClub:
    club = db.get(JournalClub, club_id)
    if club is None or not groups.is_member(db, club.group_id, user_id):
        raise NotFound("club not found")
    return club


def is_organiser(db: Session, club: JournalClub, user_id: str) -> bool:
    m = groups.membership(db, club.group_id, user_id)
    return m is not None and m.role == "admin"


def club_for_organiser(db: Session, club_id: str, user_id: str, running: bool = True) -> JournalClub:
    """The club, locked, for a group admin. `running`: refuse an ended club or an archived group."""
    club = get_club_for_member(db, club_id, user_id)
    if not is_organiser(db, club, user_id):
        raise Forbidden("Only a group admin can do this.")
    lock_club(db, club)
    if running:
        _open_group(db, club.group_id)
        if not club.active:
            raise Conflict("This journal club has ended.")
    return club


def update_club(db: Session, club_id: str, user_id: str, changes: dict[str, Any]) -> JournalClub:
    from . import sessions

    club = club_for_organiser(db, club_id, user_id, running=False)
    _open_group(db, club.group_id)
    for k in SETTINGS:
        if changes.get(k) is not None:
            setattr(club, k, _name(db, changes[k]) if k == "name" else changes[k])
    _check(club)
    active = changes.get("active")
    if active is not None and active != club.active:
        club.active = active
        if not active:
            sessions.cancel_upcoming(db, club, by=user_id)
    db.flush()
    return club


# ---------------------------------------------------------------- papers and votes
def queue_paper(db: Session, club_id: str, user_id: str, identifier: str | None,
                details: dict[str, Any] | None = None) -> ClubPaper:
    from .service import limit

    club = get_club_for_member(db, club_id, user_id)
    _open_group(db, club.group_id)
    if not club.active:
        raise Conflict("This journal club has ended.")
    pid = parse_identifier(identifier) if (identifier or "").strip() else None
    if pid is None and not details:
        raise BadRequest("Paste a DOI or arXiv link, or type in the paper's details.")
    if pid:
        _refuse_twice(db, club, pid.key)
    limit(db, user_id, "queue", 40, 3600, "You added many papers. Please try again later.")
    meta = typed_metadata(db, details, pid) if details else resolve_metadata(db, pid)  # type: ignore[arg-type]
    key = pid.key if pid else manual_key(meta["title"], meta["year"])
    lock_club(db, club)
    _refuse_twice(db, club, key)
    keep = ("doi", "arxiv_id", "authors", "references", "year", "openalex_id")
    paper = ClubPaper(club_id=club.id, group_id=club.group_id, key=key, title=meta["title"], url=meta["url"],
                      proposed_by=user_id, meta={k: meta[k] for k in keep} | {"found": meta["resolved"]})
    db.add(paper)
    db.flush()
    return paper


def _refuse_twice(db: Session, club: JournalClub, key: str) -> None:
    keys = db.execute(select(ClubPaper.key).where(ClubPaper.club_id == club.id,
                                                  ClubPaper.status.in_(("queued", "chosen")))).scalars().all()
    if key in keys:
        raise Conflict("This paper is already on the list.")
    if len(keys) >= MAX_QUEUE:
        raise BadRequest("The reading list is full. Read or remove a paper first.")


def _paper(db: Session, paper_id: str, user_id: str) -> tuple[ClubPaper, JournalClub]:
    paper = db.get(ClubPaper, paper_id)
    if paper is None:
        raise NotFound("paper not found")
    club = db.get(JournalClub, paper.club_id)
    if club is None or not groups.is_member(db, club.group_id, user_id):
        raise NotFound("paper not found")
    return paper, club


def remove_paper(db: Session, paper_id: str, user_id: str) -> None:
    paper, club = _paper(db, paper_id, user_id)
    if paper.proposed_by != user_id and not is_organiser(db, club, user_id):
        raise Forbidden("Only the person who suggested it or a group admin can remove a paper.")
    lock_club(db, club)
    db.refresh(paper)
    if paper.status != "queued":
        raise Conflict("This paper is already set for a meeting.")
    for v in db.execute(select(ClubVote).where(ClubVote.paper_id == paper.id)).scalars():
        db.delete(v)
    db.delete(paper)
    db.flush()


def vote(db: Session, paper_id: str, user_id: str) -> int:
    paper, _club = _paper(db, paper_id, user_id)
    if paper.status != "queued":
        raise Conflict("Voting is closed for this paper.")
    try:
        with db.begin_nested():
            if _my_vote(db, paper_id, user_id) is None:
                db.add(ClubVote(paper_id=paper_id, user_id=user_id))
    except IntegrityError:  # the same person's second tap got there first
        pass
    return vote_count(db, paper_id)


def unvote(db: Session, paper_id: str, user_id: str) -> int:
    paper, _club = _paper(db, paper_id, user_id)
    if paper.status != "queued":
        raise Conflict("Voting is closed for this paper.")
    row = _my_vote(db, paper_id, user_id)
    if row:
        db.delete(row)
        db.flush()
    return vote_count(db, paper_id)


def _my_vote(db: Session, paper_id: str, user_id: str) -> ClubVote | None:
    return db.execute(select(ClubVote).where(ClubVote.paper_id == paper_id, ClubVote.user_id == user_id)).scalar_one_or_none()


def vote_count(db: Session, paper_id: str) -> int:
    return db.execute(select(func.count()).select_from(ClubVote).where(ClubVote.paper_id == paper_id)).scalar_one()


def queue_rows(db: Session, club_id: str) -> list[tuple[ClubPaper, set[str]]]:
    """Papers waiting to be read with who voted for each: most votes first, then the longest waiting."""
    papers = list(db.execute(select(ClubPaper).where(ClubPaper.club_id == club_id, ClubPaper.status == "queued")).scalars())
    votes: dict[str, set[str]] = {p.id: set() for p in papers}
    if papers:
        for pid, uid in db.execute(select(ClubVote.paper_id, ClubVote.user_id).where(ClubVote.paper_id.in_(list(votes)))):
            votes[pid].add(uid)
    papers.sort(key=lambda p: (-len(votes[p.id]), aware(p.created_at), p.id))
    return [(p, votes[p.id]) for p in papers]


def pick_paper(db: Session, club_id: str) -> ClubPaper | None:
    rows = queue_rows(db, club_id)
    return rows[0][0] if rows else None
