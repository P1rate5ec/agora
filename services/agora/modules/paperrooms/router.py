from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, ID, Name
from agora.modules.staffaudit import api as staffaudit

from . import clubs, clubviews, extras, joining, litmap, meeting, privacy, scheduler, service, sessions

router = APIRouter(prefix="/paperrooms", tags=["paperrooms"])
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=10_000)]
Cadence = Literal["weekly", "biweekly", "monthly"]


class PaperDetails(BaseModel):
    """A paper typed in by hand."""

    title: str = Field(min_length=3, max_length=500)
    authors: list[Name] = Field(default_factory=list, max_length=100)
    year: int | None = Field(default=None, ge=1000, le=2200)
    abstract: str = Field(default="", max_length=6000)
    url: str = Field(default="", max_length=500)


class CreateRoom(BaseModel):
    identifier: str | None = Field(default=None, max_length=300)
    audience: str = Field("mine", max_length=CODE)
    details: PaperDetails | None = None
    ai_summary: bool | None = None
    join_existing: bool = False


class AudienceIn(BaseModel):
    audience: Literal["mine", "network"]


class SummaryIn(BaseModel):
    text: str = Field(max_length=3000)


class HiddenIn(BaseModel):
    hidden: bool


class MutedIn(BaseModel):
    muted: bool


class TranslateIn(BaseModel):
    text: str = Field(min_length=1, max_length=extras.MAX_TEXT)
    target_language: str = Field(min_length=2, max_length=40)


class ClubIn(BaseModel):
    group_id: str = Field(max_length=ID)
    name: str = Field(min_length=1, max_length=200)
    cadence: str = Field("weekly", max_length=CODE)
    duration_min: int = Field(60, ge=15, le=240)
    window_days: int = Field(3, ge=1, le=14)
    wake_start: float = Field(8.0, ge=0, le=24)
    wake_end: float = Field(21.0, ge=0, le=24)
    start_after: datetime | None = None
    auto_schedule: bool = False
    timezone: str | None = Field(default=None, max_length=64)


class ClubChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    cadence: Cadence | None = None
    duration_min: int | None = Field(default=None, ge=15, le=240)
    window_days: int | None = Field(default=None, ge=1, le=14)
    wake_start: float | None = Field(default=None, ge=0, le=24)
    wake_end: float | None = Field(default=None, ge=0, le=24)
    auto_schedule: bool | None = None
    timezone: str | None = Field(default=None, max_length=64)
    active: bool | None = None


class PaperIn(BaseModel):
    identifier: str | None = Field(default=None, max_length=300)
    details: PaperDetails | None = None


class MeetingIn(BaseModel):
    start_at: datetime
    paper_id: str | None = Field(default=None, max_length=ID)


class MeetingChange(BaseModel):
    start_at: datetime | None = None
    paper_id: str | None = Field(default=None, max_length=ID)


# ---------------------------------------------------------------- rooms
@router.post("")
def create_room(body: CreateRoom, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    room, created = service.room_for_paper_obj(db, body.identifier, p.user_id, body.audience,
                                               body.details.model_dump() if body.details else None, body.ai_summary,
                                               body.join_existing)
    return {**service.room_view(db, room, p.user_id), "created": created}


@router.get("")
def my_rooms(limit: Limit = 50, offset: Offset = 0, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    rooms = service.list_rooms(db, p.user_id, limit + 1, offset)
    return {"rooms": rooms[:limit], "more": len(rooms) > limit}


@router.get("/lookup")
def look_up(identifier: Annotated[str, Query(max_length=300)], p: Principal = Depends(require_member_human),
            db: Session = Depends(get_db)):
    return service.look_up(db, identifier, p.user_id)


@router.get("/open")
def open_rooms(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Rooms my connections opened to their network, that I may walk into."""
    return {"rooms": joining.open_rooms(db, p.user_id)}


@router.post("/translate")
def translate(body: TranslateIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return extras.translate(body.text, body.target_language, db, p.user_id)


# ---------------------------------------------------------------- journal clubs
@router.post("/clubs")
def create_club(body: ClubIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return clubviews.club_view(db, clubs.create_club(db, p.user_id, **body.model_dump()), p.user_id)


@router.get("/clubs")
def my_clubs(group_id: Annotated[str | None, Query(max_length=ID)] = None, limit: Limit = 50, offset: Offset = 0,
             p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    rows = clubviews.my_clubs(db, p.user_id, group_id, limit + 1, offset)
    return {"clubs": rows[:limit], "more": len(rows) > limit}


@router.post("/clubs/run-due")
def run_due(p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)):
    """Staff only (audited): run the scheduler's job now. It runs by itself in the worker every 15 minutes."""
    staffaudit.record(db, p, "paperrooms.run_due", (), ("paperrooms_clubs", None))
    return scheduler.schedule_due_sessions(db, datetime.now(UTC))


@router.get("/clubs/{club_id}")
def get_club(club_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return clubviews.club_view(db, clubs.get_club_for_member(db, club_id, p.user_id), p.user_id)


@router.patch("/clubs/{club_id}")
def change_club(club_id: str, body: ClubChange, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    club = clubs.update_club(db, club_id, p.user_id, body.model_dump(exclude_unset=True))
    return clubviews.club_view(db, club, p.user_id)


@router.put("/clubs/{club_id}/reminders")
def reminders(club_id: str, body: MutedIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    club = clubs.get_club_for_member(db, club_id, p.user_id)
    return {"muted": service.set_pref(db, p.user_id, sessions.MUTE, club.id, body.muted)}


@router.post("/clubs/{club_id}/papers")
def queue_paper(club_id: str, body: PaperIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    paper = clubs.queue_paper(db, club_id, p.user_id, body.identifier, body.details.model_dump() if body.details else None)
    return {"id": paper.id, "title": paper.title, "url": paper.url, "found": bool((paper.meta or {}).get("found"))}


@router.delete("/clubs/papers/{paper_id}")
def remove_paper(paper_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    clubs.remove_paper(db, paper_id, p.user_id)
    return {"removed": True}


@router.post("/clubs/papers/{paper_id}/vote")
def vote(paper_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return {"votes": clubs.vote(db, paper_id, p.user_id)}


@router.delete("/clubs/papers/{paper_id}/vote")
def unvote(paper_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return {"votes": clubs.unvote(db, paper_id, p.user_id)}


@router.get("/clubs/{club_id}/times")
def suggested_times(club_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Times that suit the most members; counts only."""
    return {"times": scheduler.suggestions(db, clubs.get_club_for_member(db, club_id, p.user_id), p.user_id)}


@router.post("/clubs/{club_id}/sessions", status_code=201)
def set_meeting(club_id: str, body: MeetingIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    sess = sessions.set_meeting(db, club_id, p.user_id, body.start_at, body.paper_id)
    return _meeting(sess)


@router.post("/clubs/{club_id}/schedule")
def schedule_now(club_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    """Let Agora pick the fairest time for the next meeting."""
    return _meeting(scheduler.schedule_now(db, club_id, p.user_id))


@router.patch("/clubs/sessions/{session_id}")
def change_meeting(session_id: str, body: MeetingChange, p: Principal = Depends(require_member_human),
                   db: Session = Depends(get_db)):
    return _meeting(sessions.change_meeting(db, session_id, p.user_id, body.start_at, body.paper_id))


@router.post("/clubs/sessions/{session_id}/cancel")
def cancel_meeting(session_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    sessions.cancel_meeting(db, session_id, p.user_id)
    return {"cancelled": True}


def _meeting(sess: Any) -> dict[str, Any]:
    return {"session_id": sess.id if sess else None, "start_at": sess.start_at.isoformat() if sess else None,
            "jitsi_url": meeting.link(sess.id) if sess else None}


@router.get("/admin/outcomes")
def outcomes(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)):
    """Counts only: is this feature working? Never ids, names or titles."""
    return privacy.outcomes(db)


@router.get("/maps/{group_id}")
def literature_map(group_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return litmap.literature_map(db, group_id, p.user_id)


# ---------------------------------------------------------------- one room
@router.get("/{room_id}")
def get_room(room_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.room_view(db, service.get_room_for_member(db, room_id, p.user_id), p.user_id)


@router.get("/{room_id}/door")
def door(room_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """What a connection of the host sees before walking in; 404 for everyone who may not."""
    return joining.door(db, room_id, p.user_id)


@router.get("/{room_id}/network")
def network(room_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """My connections who wrote or cited this paper: for me only."""
    return {"people": service.network_citers(db, service.get_room_for_member(db, room_id, p.user_id), p.user_id)}


@router.post("/{room_id}/join")
def join(room_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return service.room_view(db, service.join_room(db, room_id, p.user_id), p.user_id)


@router.post("/{room_id}/leave")
def leave(room_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    service.leave_room(db, room_id, p.user_id)
    return {"left": True}


@router.put("/{room_id}/audience")
def set_audience(room_id: str, body: AudienceIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return service.room_view(db, service.set_audience(db, room_id, p.user_id, body.audience), p.user_id)


@router.put("/{room_id}/details")
def set_details(room_id: str, body: PaperDetails, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return service.room_view(db, service.set_details(db, room_id, p.user_id, body.model_dump()), p.user_id)


@router.post("/{room_id}/regenerate")
def regenerate(room_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    room = service.regenerate(db, room_id, p.user_id)
    return {"summary": room.summary, "questions": room.questions, "summary_is_ai": bool(room.summary),
            "summary_state": room.summary_state}


@router.put("/{room_id}/summary")
def write_summary(room_id: str, body: SummaryIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    """A member's own summary in place of the AI text; empty text removes it."""
    return service.room_view(db, service.write_summary(db, room_id, p.user_id, body.text), p.user_id)


@router.put("/{room_id}/summary/hidden")
def hide_summary(room_id: str, body: HiddenIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Hide the AI summary for me only."""
    return {"hidden": service.hide_summary(db, room_id, p.user_id, body.hidden)}
