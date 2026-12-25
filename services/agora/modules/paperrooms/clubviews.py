"""What a member sees of a journal club."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.models import Group, GroupMember

from . import meeting
from .clubs import is_organiser, queue_rows
from .models import ClubPaper, ClubSession, JournalClub
from .service import has_pref
from .sessions import MUTE, attendees
from .slots import aware

HISTORY = 20


def _paper(p: ClubPaper | None) -> dict[str, Any] | None:
    if p is None:
        return None
    meta = p.meta or {}
    return {"id": p.id, "title": p.title, "url": p.url, "authors": (meta.get("authors") or [])[:3], "year": meta.get("year")}


def session_view(s: ClubSession, paper: ClubPaper | None, viewer_id: str, people: int) -> dict[str, Any]:
    """Counts only: nobody learns who a time does not suit."""
    return {"id": s.id, "start_at": aware(s.start_at).isoformat(), "end_at": aware(s.end_at).isoformat(),
            "status": s.status, "jitsi_url": meeting.link(s.id) if s.status == "scheduled" else None,
            "paper_id": s.paper_id, "paper": _paper(paper), "chosen_by": s.chosen_by,
            "fit": len(s.fit_user_ids or []), "missed": len(s.missed_user_ids or []), "people": people,
            "suits_me": viewer_id in (s.fit_user_ids or [])}


def club_view(db: Session, club: JournalClub, viewer_id: str) -> dict[str, Any]:
    from agora.modules.profile import api as profile

    q = select(ClubSession).where(ClubSession.club_id == club.id)
    coming = list(db.execute(q.where(ClubSession.status == "scheduled").order_by(ClubSession.start_at)).scalars())
    past = list(db.execute(q.where(ClubSession.status == "done").order_by(ClubSession.start_at.desc()).limit(HISTORY)).scalars())
    pids = [s.paper_id for s in [*coming, *past] if s.paper_id]
    papers = {p.id: p for p in db.execute(select(ClubPaper).where(ClubPaper.id.in_(pids))).scalars()} if pids else {}
    queue = queue_rows(db, club.id)
    names = profile.visible_names(db, {p.proposed_by for p, _ in queue}, viewer_id)
    organiser = is_organiser(db, club, viewer_id)
    people = len(attendees(db, club))
    group = db.get(Group, club.group_id)
    return {
        "id": club.id, "group_id": club.group_id, "group_name": group.name if group else "", "name": club.name,
        "cadence": club.cadence, "duration_min": club.duration_min, "window_days": club.window_days,
        "wake_start": club.wake_start, "wake_end": club.wake_end, "timezone": club.timezone,
        "auto_schedule": club.auto_schedule, "active": club.active,
        "archived": group is None or group.status == "archived", "is_organiser": organiser, "people": people,
        "reminders_muted": has_pref(db, viewer_id, MUTE, club.id),
        "queue": [{**(_paper(p) or {}), "votes": len(who), "voted": viewer_id in who,
                   "by": "You" if p.proposed_by == viewer_id else names.get(p.proposed_by, "A member"),
                   "can_remove": organiser or p.proposed_by == viewer_id} for p, who in queue],
        "sessions": [session_view(s, papers.get(s.paper_id or ""), viewer_id, people) for s in [*coming, *past]],
    }


def my_clubs(db: Session, user_id: str, group_id: str | None = None, count: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    q = (select(JournalClub, Group, GroupMember.role).join(Group, Group.id == JournalClub.group_id)
         .join(GroupMember, GroupMember.group_id == Group.id)
         .where(GroupMember.user_id == user_id, GroupMember.left_at.is_(None)))
    if group_id:
        q = q.where(JournalClub.group_id == group_id)
    rows = db.execute(q.order_by(JournalClub.active.desc(), JournalClub.created_at.desc(), JournalClub.id)
                      .limit(count).offset(offset)).all()
    ids = [c.id for c, _, _ in rows]
    if not ids:
        return []
    nexts: dict[str, ClubSession] = {}
    for s in db.execute(select(ClubSession).where(ClubSession.club_id.in_(ids), ClubSession.status == "scheduled")
                        .order_by(ClubSession.start_at)).scalars():
        nexts.setdefault(s.club_id, s)
    pids = [s.paper_id for s in nexts.values() if s.paper_id]
    titles = dict(db.execute(select(ClubPaper.id, ClubPaper.title).where(ClubPaper.id.in_(pids))).all()) if pids else {}
    waiting = dict(db.execute(select(ClubPaper.club_id, func.count()).where(
        ClubPaper.club_id.in_(ids), ClubPaper.status == "queued").group_by(ClubPaper.club_id)).all())
    return [{"id": c.id, "name": c.name, "group_id": g.id, "group_name": g.name, "cadence": c.cadence,
             "active": c.active and g.status != "archived", "auto_schedule": c.auto_schedule,
             "is_organiser": role == "admin", "queued": waiting.get(c.id, 0),
             "next": {"start_at": aware(n.start_at).isoformat(), "end_at": aware(n.end_at).isoformat(),
                      "title": titles.get(n.paper_id or "")} if (n := nexts.get(c.id)) else None} for c, g, role in rows]
