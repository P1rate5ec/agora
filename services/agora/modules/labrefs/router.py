"""Two-Way References routes. Behind AGORA_FLAG_LABREFS (off by default: needs legal review). People only: an AI agent
gets nothing here, not even lists."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_human, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, ID
from agora.modules.staffaudit import api as staffaudit

from . import asking, conversations, service, staff


def _flag() -> None:
    if not service.flag_enabled():
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(prefix="/labrefs", tags=["labrefs"], dependencies=[Depends(_flag)])


class LabIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    pi_orcid: str = Field(min_length=4, max_length=64)
    institution: str = Field(default="", max_length=200)
    institution_domain: str = Field(default="", max_length=200)


class ClaimIn(BaseModel):
    status: str = Field("former", max_length=CODE)
    evidence: str = Field(max_length=CODE)
    open_to_questions: bool | None = None


class OpenIn(BaseModel):
    open_to_questions: bool


class InquiryIn(BaseModel):
    lab_id: str = Field(max_length=ID)
    understood: bool = False


class RespondIn(BaseModel):
    accept: bool
    understood: bool = False


class AnswersIn(BaseModel):
    """Every question may be left out."""

    mentoring: int | None = Field(None, ge=1, le=5)
    hours: int | None = Field(None, ge=1, le=5)
    authorship_fairness: int | None = Field(None, ge=1, le=5)
    funding_stability: int | None = Field(None, ge=1, le=5)
    would_join_again: Literal["yes", "no", "unsure"] | None = None


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class EndIn(BaseModel):
    take_back: bool = False


class ReportIn(BaseModel):
    reason: str = Field(default="other", max_length=200)
    details: str = Field(default="", max_length=1000)
    close: bool = False


class StaffCloseIn(BaseModel):
    reason: str = Field(min_length=10, max_length=500)
    bar: Literal["candidate", "member"] | None = None


class HideIn(BaseModel):
    hidden: bool
    reason: str = Field(min_length=10, max_length=500)


# ---------------------------------------------------------------- labs
@router.get("/labs")
def list_labs(q: str = Query("", max_length=200), limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100_000),
              p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return [service.lab_view(lab) for lab in service.list_labs(db, q, limit, offset)]


@router.post("/labs", status_code=201)
def create_lab(body: LabIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return service.lab_view(service.create_lab(db, p.user_id, body.name, body.pi_orcid, body.institution_domain, body.institution))


@router.get("/labs/{lab_id}")
def get_lab(lab_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return service.lab_view(service.get_lab(db, lab_id))


@router.get("/labs/{lab_id}/availability")
def availability(lab_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """A yes/no published once a week, plus reasons about the asker: never how many people, never a live answer."""
    return asking.availability(db, p.user_id, lab_id)


@router.post("/labs/{lab_id}/affiliations", status_code=201)
def claim(lab_id: str, body: ClaimIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    aff = service.claim_affiliation(db, p.user_id, lab_id, body.status, body.evidence, body.open_to_questions)
    if aff is None:  # returned, not raised, so that the failed attempt is counted
        return JSONResponse({"detail": "could not verify this affiliation"}, status_code=400)
    return service.aff_view(aff, service.get_lab(db, lab_id))


@router.get("/affiliations/me")
def my_affiliations(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return service.my_affiliations(db, p.user_id)


@router.patch("/affiliations/{aff_id}")
def set_open(aff_id: str, body: OpenIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return service.set_open(db, p.user_id, aff_id, body.open_to_questions)


@router.delete("/affiliations/{aff_id}")
def remove_affiliation(aff_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    service.remove_affiliation(db, p.user_id, aff_id)
    return {"removed": True}


# ---------------------------------------------------------------- asking and being asked
@router.post("/inquiries", status_code=201)
def open_inquiry(body: InquiryIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    inq = asking.open_inquiry(db, p.user_id, body.lab_id, body.understood)
    return conversations.inquiry_view(db, p.user_id, inq.id)


@router.get("/inquiries")
def my_inquiries(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return conversations.my_inquiries(db, p.user_id)


@router.get("/inquiries/{inquiry_id}")
def get_inquiry(inquiry_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return conversations.inquiry_view(db, p.user_id, inquiry_id)


@router.post("/inquiries/{inquiry_id}/close")
def close_inquiry(inquiry_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    asking.close_inquiry(db, p.user_id, inquiry_id)
    return {"status": "closed"}


@router.get("/inbox")
def inbox(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return asking.inbox(db, p.user_id)


@router.post("/invites/{invite_id}/respond")
def respond(invite_id: str, body: RespondIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return asking.respond_invite(db, p.user_id, invite_id, body.accept, body.understood)


# ---------------------------------------------------------------- conversations
@router.get("/threads")
def my_threads(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Conversations where I answer (the ones I asked for are under my inquiries)."""
    return conversations.my_threads(db, p.user_id)


@router.get("/threads/{thread_id}")
def get_thread(thread_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return conversations.thread_view(db, p.user_id, thread_id)


@router.post("/threads/{thread_id}/answers")
def answers(thread_id: str, body: AnswersIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    conversations.submit_answers(db, p.user_id, thread_id, body.model_dump())
    return conversations.thread_view(db, p.user_id, thread_id)


@router.post("/threads/{thread_id}/messages", status_code=201)
def post_message(thread_id: str, body: MessageIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return conversations.post_message(db, p.user_id, thread_id, body.body)


@router.post("/threads/{thread_id}/end")
def end_thread(thread_id: str, body: EndIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    conversations.end_thread(db, p.user_id, thread_id, body.take_back)
    return {"status": "closed"}


@router.post("/threads/{thread_id}/report")
def report(thread_id: str, body: ReportIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return conversations.report_thread(db, p.user_id, thread_id, body.reason, body.details, body.close)


# ---------------------------------------------------------------- staff
@router.get("/admin/threads")
def staff_list(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)):
    return staffaudit.audited(db, p, "labrefs.report_queue", staff.reported(db), ("labrefs_threads", None))


@router.get("/admin/threads/{thread_id}")
def staff_read(thread_id: str, reason: str = Query(min_length=10, max_length=500),
               p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)):
    return staff.read(db, p, thread_id, reason)


@router.post("/admin/threads/{thread_id}/close")
def staff_close(thread_id: str, body: StaffCloseIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)):
    return staff.close(db, p, thread_id, body.reason, body.bar)


@router.post("/admin/labs/{lab_id}/hide")
def staff_hide_lab(lab_id: str, body: HideIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)):
    return staff.hide_lab(db, p, lab_id, body.hidden, body.reason)


@router.get("/admin/outcomes")
def outcomes(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)):
    """Counts only: is this feature working? Never ids or names."""
    return staff.outcomes(db)
