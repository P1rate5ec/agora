from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, TEXT
from agora.modules.staffaudit import api as staffaudit

from . import ai, reading
from . import service as svc

router = APIRouter(prefix="/coldread", tags=["coldread"])


class SubmitIn(BaseModel):
    title: str = Field(default="", max_length=300)
    abstract: str = Field(max_length=5000)
    target: str = Field("anyone", max_length=TEXT)
    target_field: str = Field(default="", max_length=200)


class VolunteerIn(BaseModel):
    active: bool = True


class OpenIn(BaseModel):
    ack_confidentiality: bool = False


class AnswerIn(BaseModel):
    about: str = Field(max_length=2500)
    found: str = Field(max_length=2500)
    matters: str = Field(max_length=2500)
    confused: str = Field(max_length=2500)
    thanks_ok: bool = False


class ReadDeclineIn(BaseModel):
    never_again: bool = False


class HelpfulIn(BaseModel):
    helpful: bool
    note: str = Field(default="", max_length=1300)


class ReportIn(BaseModel):
    reason: str = Field(max_length=CODE)
    details: str = Field(default="", max_length=400)


@router.get("/me")
def me(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    """Do I volunteer, how much have I read, how many readers will I get, may I read more today, is there an AI reader."""
    return svc.me(db, p.user_id)


@router.post("/volunteer")
def volunteer(body: VolunteerIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return svc.volunteer(db, p.user_id, body.active)


# ---- authors
@router.post("/submissions")
def submit(body: SubmitIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return svc.submit(db, p.user_id, body.abstract, body.title, body.target, body.target_field)


@router.get("/submissions")
def my_submissions(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0, le=100_000),
                   p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return svc.my_submissions(db, p.user_id, limit, offset)


@router.get("/submissions/{sub_id}")
def submission(sub_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return svc.author_view(db, sub_id, p.user_id)


@router.delete("/submissions/{sub_id}")
def delete(sub_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    svc.delete_submission(db, sub_id, p.user_id)
    return {"ok": True}


@router.post("/submissions/{sub_id}/close")
def close(sub_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return svc.close(db, sub_id, p.user_id)


def _allow_ai(db: Session, user_id: str) -> None:
    from agora.modules.moderation import api as mod
    if not mod.allow_action(db, user_id, "coldread.ai", 20, 86400):
        raise HTTPException(429, "that is enough for today; please try again tomorrow")
    db.commit()  # no lock is held while the model writes


@router.post("/submissions/{sub_id}/compare")
def compare(sub_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    svc.own_sub(db, sub_id, p.user_id)
    _allow_ai(db, p.user_id)
    return ai.compare(db, sub_id, p.user_id)


@router.post("/submissions/{sub_id}/ai-reader")
def ai_reader(sub_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    ai.check_ai_reader(db, sub_id, p.user_id)
    _allow_ai(db, p.user_id)
    return ai.add_ai_reader(db, sub_id, p.user_id)


@router.post("/readings/{reading_id}/helpful")
def helpful(reading_id: str, body: HelpfulIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return svc.mark_helpful(db, reading_id, p.user_id, body.helpful, body.note)


@router.post("/readings/{reading_id}/report", status_code=201)
def report_reading(reading_id: str, body: ReportIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return svc.report_reading(db, reading_id, p.user_id, body.reason, body.details)


# ---- readers
@router.get("/invitations")
def invitations(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return reading.invitations(db, p.user_id)


@router.post("/reads/{assignment_id}/open")
def open_read(assignment_id: str, body: OpenIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return reading.open_read(db, assignment_id, p.user_id, body.ack_confidentiality)


@router.get("/reads/{assignment_id}")
def current_read(assignment_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    """The read I opened: its text while my 60 seconds run, then only the questions."""
    return reading.current_read(db, assignment_id, p.user_id)


@router.post("/reads/{assignment_id}/answer")
def answer(assignment_id: str, body: AnswerIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    words = body.model_dump()
    return reading.answer(db, assignment_id, p.user_id, words, thanks_ok=words.pop("thanks_ok"))


@router.post("/reads/{assignment_id}/decline")
def decline(assignment_id: str, body: ReadDeclineIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return reading.decline(db, assignment_id, p.user_id, body.never_again)


@router.post("/reads/{assignment_id}/report", status_code=201)
def report_abstract(assignment_id: str, body: ReportIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return reading.report_abstract(db, assignment_id, p.user_id, body.reason, body.details)


# ---- staff
@router.post("/maintenance")
def maintenance(p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> dict:
    staffaudit.record(db, p, "coldread.maintenance", (), ("coldread", None))
    return svc.maintenance(db)


@router.get("/staff/outcomes")
def staff_outcomes(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    """Staff: the last 30 days in counts (no ids, no content)."""
    return svc.outcomes(db)
