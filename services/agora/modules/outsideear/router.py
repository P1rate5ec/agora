"""Outside Ear routes. Every one needs a person: an AI agent can neither read nor write here."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_human, require_member_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.modules.staffaudit import api as staffaudit

from . import advisers, reports, service, texts, thanks
from . import conversations as conv

router = APIRouter(prefix="/outsideear", tags=["outsideear"])


class AdviserIn(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=20)
    monthly_capacity: int = Field(default=2, ge=1, le=20)
    active: bool = True


class RequestIn(BaseModel):
    situation: str = Field(min_length=1, max_length=4000)
    topics: str = Field(min_length=1, max_length=500)
    named_parties: list[str] = Field(default_factory=list, max_length=20)
    named_people: list[str] = Field(default_factory=list, max_length=20)
    verified_only: bool = True
    use_pen_name: bool = False


class RespondIn(BaseModel):
    accept: bool


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class CloseIn(BaseModel):
    avoid: bool = False


class ReportIn(BaseModel):
    reason: str = Field(default="other", max_length=200)
    note: str = Field(default="", max_length=2000)
    include_messages: bool = False
    close: bool = False


class ThanksIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    count_on_profile: bool = False
    reveal_identity_ack: bool = False


class ThanksAnswerIn(BaseModel):
    accept: bool
    reveal_identity_ack: bool = False


class StaffOpenIn(BaseModel):
    reason: str = Field(min_length=10, max_length=1000)
    grant_id: str | None = Field(default=None, max_length=64)


class StaffResolveIn(BaseModel):
    action: Literal["dismiss", "remove"]


@router.get("/resources")
def resources():
    return texts.resources()


# ---- advisers
@router.put("/adviser")
def volunteer(body: AdviserIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return advisers.view(db, advisers.volunteer(db, p.user_id, body.topics, body.monthly_capacity, body.active))


@router.get("/adviser/me")
def adviser_me(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    adv = advisers.mine(db, p.user_id)
    if adv is None:
        raise NotFound(service.NOT_FOUND)
    return advisers.view(db, adv)


@router.delete("/adviser", status_code=204)
def leave(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    advisers.leave(db, p.user_id)


# ---- asking
@router.post("/requests", status_code=201)
def create_request(body: RequestIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    req = service.create_request(db, p.user_id, body.situation, body.topics, body.named_parties, body.named_people,
                                 body.verified_only, body.use_pen_name)
    return service.request_view(db, req)


@router.get("/requests")
def my_requests(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return service.my_requests(db, p.user_id)


@router.get("/requests/{request_id}")
def get_request(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return service.request_view(db, service.get_own_request(db, p.user_id, request_id))


@router.post("/requests/{request_id}/close")
def close_request(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    service.close_request(db, p.user_id, request_id)
    return {"status": "closed"}


@router.post("/requests/{request_id}/again", status_code=201)
def ask_again(request_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return service.request_view(db, service.ask_again(db, p.user_id, request_id))


# ---- offers
@router.get("/offers")
def offers(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return service.offers_for(db, p.user_id)


@router.post("/offers/{offer_id}/respond")
def respond(offer_id: str, body: RespondIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return conv.respond_offer(db, p.user_id, offer_id, body.accept)


# ---- conversations
@router.get("/conversations")
def my_conversations(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return conv.my_conversations(db, p.user_id)


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return conv.conversation_view(db, p.user_id, conv_id)


@router.post("/conversations/{conv_id}/messages", status_code=201)
def post_message(conv_id: str, body: MessageIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    return conv.post_message(db, p.user_id, conv_id, body.body)


@router.post("/conversations/{conv_id}/close")
def close(conv_id: str, body: CloseIn | None = None, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    conv.close(db, p.user_id, conv_id, bool(body and body.avoid))
    return {"status": "closed"}


@router.post("/conversations/{conv_id}/report")
def report(conv_id: str, body: ReportIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return reports.file(db, p.user_id, conv_id, body.reason, body.note, body.include_messages, body.close)


@router.post("/conversations/{conv_id}/thanks", status_code=201)
def thank(conv_id: str, body: ThanksIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return thanks.thank(db, p.user_id, conv_id, body.text, body.count_on_profile, body.reveal_identity_ack)


@router.post("/conversations/{conv_id}/thanks/profile")
def thanks_on_profile(conv_id: str, body: ThanksAnswerIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return thanks.answer_profile(db, p.user_id, conv_id, body.accept, body.reveal_identity_ack)


# ---- staff (reports.py: staff act on a side of a conversation, not on a name)
@router.get("/admin/reports")
def report_queue(status: Literal["open", "resolved"] = "open", p: Principal = Depends(staffaudit.staff_human),
                 db: Session = Depends(get_db)):
    return staffaudit.audited(db, p, "outsideear.report_queue", reports.queue(db, status))


@router.post("/admin/reports/{report_id}/open")
def open_report(report_id: str, body: StaffOpenIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)):
    return reports.open_report(db, p, report_id, body.reason, body.grant_id)


@router.post("/admin/reports/{report_id}/resolve")
def resolve_report(report_id: str, body: StaffResolveIn, p: Principal = Depends(staffaudit.staff_human),
                   db: Session = Depends(get_db)):
    return reports.resolve(db, p, report_id, body.action)


@router.post("/admin/reports/{report_id}/identity")
def reveal(report_id: str, body: StaffOpenIn, p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)):
    return reports.reveal(db, p, report_id, body.reason, body.grant_id)
