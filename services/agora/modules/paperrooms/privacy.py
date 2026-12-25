"""Export and deletion of one member's data in every table of this module, and the counts-only outcome figures."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember

from .models import ClubPaper, ClubSession, ClubVote, JournalClub, MemberPref, PaperRoom
from .sessions import held_between


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    gids = [g.id for g in groups.groups_of(db, user_id)]
    in_mine = PaperRoom.group_id.in_(gids)
    rooms = db.execute(select(PaperRoom).where(in_mine | (PaperRoom.created_by == user_id)
                                               | (PaperRoom.member_summary_by == user_id))).scalars().all()
    clubs = db.execute(select(JournalClub).where(JournalClub.group_id.in_(gids) | (JournalClub.created_by == user_id))).scalars().all()
    proposed = db.execute(select(ClubPaper).where(ClubPaper.proposed_by == user_id)).scalars().all()
    votes = db.execute(select(ClubVote).where(ClubVote.user_id == user_id)).scalars().all()
    prefs = db.execute(select(MemberPref).where(MemberPref.user_id == user_id)).scalars().all()
    return {
        "paper_rooms": [{"id": r.id, "title": r.title, "doi": r.doi, "arxiv_id": r.arxiv_id, "created_by_me": r.created_by == user_id,
                         "my_summary": r.member_summary if r.member_summary_by == user_id else None} for r in rooms],
        "club_memberships": [{"club_id": c.id, "name": c.name, "group_id": c.group_id, "created_by_me": c.created_by == user_id,
                              "times_outside_my_hours": int((c.burden or {}).get(user_id, 0))} for c in clubs],
        "papers_proposed": [{"id": p.id, "title": p.title, "key": p.key} for p in proposed],
        "votes": [{"paper_id": v.paper_id} for v in votes],
        "switches": [{"kind": p.kind, "for": p.ref_id} for p in prefs],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    """Votes, switches and what the member wrote go; a room or club other people use stays, without their name."""
    db.execute(delete(ClubVote).where(ClubVote.user_id == user_id))
    db.execute(delete(MemberPref).where(MemberPref.user_id == user_id))
    for room in db.execute(select(PaperRoom).where((PaperRoom.created_by == user_id)
                                                   | (PaperRoom.member_summary_by == user_id))).scalars().all():
        if room.member_summary_by == user_id:
            room.member_summary, room.member_summary_by = "", None
        if room.created_by == user_id:
            if not [m for m in groups.member_ids(db, room.group_id, humans_only=True) if m != user_id]:
                db.execute(delete(MemberPref).where(MemberPref.ref_id == room.id))
                db.delete(room)
                continue
            room.created_by, room.audience = "", "mine"  # nobody's connections can walk in any more
    for paper in db.execute(select(ClubPaper).where(ClubPaper.proposed_by == user_id)).scalars():
        paper.proposed_by = ""
    group_ids = select(GroupMember.group_id).where(GroupMember.user_id == user_id)  # past memberships too
    for club in db.execute(select(JournalClub).where((JournalClub.created_by == user_id)
                                                     | JournalClub.group_id.in_(group_ids))).scalars():
        if club.created_by == user_id:
            club.created_by = ""
        if user_id in (club.burden or {}):
            club.burden = {k: v for k, v in club.burden.items() if k != user_id}
        for s in db.execute(select(ClubSession).where(ClubSession.club_id == club.id)).scalars():
            if user_id in (s.fit_user_ids or []) or user_id in (s.missed_user_ids or []):
                s.fit_user_ids = [u for u in s.fit_user_ids or [] if u != user_id]
                s.missed_user_ids = [u for u in s.missed_user_ids or [] if u != user_id]
    db.flush()


def outcomes(db: Session, now: datetime | None = None) -> dict[str, Any]:
    """The feature's success measure, counts only: rooms opened, people per room, meetings held."""
    now = now or utcnow()
    week = now - timedelta(days=7)
    rooms = db.execute(select(func.count()).select_from(PaperRoom).where(PaperRoom.created_at > week)).scalar_one()
    total = db.execute(select(func.count()).select_from(PaperRoom)).scalar_one()
    seats = db.execute(select(func.count()).select_from(GroupMember).join(Group, Group.id == GroupMember.group_id).where(
        GroupMember.left_at.is_(None), Group.id.in_(select(PaperRoom.group_id)))).scalar_one()
    running = db.execute(select(func.count()).select_from(JournalClub).where(JournalClub.active.is_(True))).scalar_one()
    return {"days": 7, "rooms_opened": rooms, "people_per_room": round(seats / total, 1) if total else None,
            "clubs_running": running, "meetings_held": held_between(db, week, now)}
