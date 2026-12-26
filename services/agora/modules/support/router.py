"""Support routes. Members (human, past the age check) write in; staff answer from a queue; signed-out visitors may
write in only about getting into their account."""
from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.db import get_db
from agora.fieldlimits import CODE
from agora.modules.account.api import MemberHuman
from agora.modules.staffaudit import api as staffaudit

from . import crashes, service
from .service import CATEGORIES, PRIVACY_KINDS, QUEUE_CATEGORIES, STATUSES

router = APIRouter(prefix="/support", tags=["support"])

Category = Literal[CATEGORIES]  # type: ignore[valid-type]
QueueCategory = Literal[QUEUE_CATEGORIES]  # type: ignore[valid-type]
PrivacyKind = Literal[PRIVACY_KINDS]  # type: ignore[valid-type]
Status = Literal[STATUSES]  # type: ignore[valid-type]
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


class TicketIn(BaseModel):
    category: Category
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=5000)
    privacy_kind: PrivacyKind | None = None


class AgoraFeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: str = Field(default="", max_length=5000)


class SignedOutIn(BaseModel):
    email: str = Field(max_length=254)
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=5000)
    category: str = Field("account", max_length=CODE)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if not EMAIL_RE.match(v.strip()):
            raise ValueError("enter an email address we can reply to")
        return v.strip()


class ReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class StaffReplyIn(ReplyIn):
    status: Status = "waiting"


class StatusIn(BaseModel):
    status: Status


class CrashIn(BaseModel):
    route: str = Field(max_length=300, pattern=crashes.ROUTE)
    digest: str = Field(default="", max_length=40, pattern=crashes.DIGEST)
    platform: Literal["web", "ios", "android"] = "web"
    release: str = Field(default="", max_length=40, pattern=crashes.RELEASE)


@router.post("/crash", status_code=202)
def crash(body: CrashIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """The web or phone app hit an error. Anonymous on purpose: any sign-in sent along is ignored."""
    ip = request.client.host if request.client else None
    if not crashes.allowed(request.app.state, service.sender_key(ip)):
        raise HTTPException(status_code=429, detail="Too many reports. Wait a minute.")
    crashes.record(db, body.route, body.digest, platform=body.platform, release=body.release)
    return {"counted": True}


@router.get("/crashes")
def crash_counts(days: int = Query(7, ge=1, le=crashes.KEEP_DAYS), p: Principal = Depends(staffaudit.staff_human),
                 db: Session = Depends(get_db)) -> dict:
    staffaudit.record(db, p, "support.crashes_view", (), ("support_crashes", str(days)))
    return crashes.summary(db, days)


@router.get("/categories")
def categories() -> dict:
    return {"categories": list(CATEGORIES), "privacy_kinds": list(PRIVACY_KINDS),
            "signed_out_categories": list(service.SIGNED_OUT_CATEGORIES)}


@router.post("/tickets", status_code=201)
def create(body: TicketIn, p: MemberHuman, db: Session = Depends(get_db)) -> dict:
    t = service.create_ticket(db, p.user_id, body.category, body.subject, body.body, body.privacy_kind)
    return service.to_dict(db, t, with_messages=True)


@router.post("/feedback", status_code=201)
def feedback(body: AgoraFeedbackIn, p: MemberHuman, db: Session = Depends(get_db)) -> dict:
    """ "How is Agora working for you?": a ticket of its own topic in the staff queue (service.create_feedback)."""
    return service.to_dict(db, service.create_feedback(db, p.user_id, body.rating, body.text), with_messages=True)


@router.post("/contact", status_code=201)
def contact_signed_out(body: SignedOutIn, request: Request, db: Session = Depends(get_db)) -> dict:
    ip = request.client.host if request.client else None
    t = service.create_signed_out(db, ip, body.email, body.subject, body.body, body.category)
    return {"id": t.id, "status": t.status, "received": True}


@router.get("/tickets")
def mine(p: MemberHuman, db: Session = Depends(get_db)) -> dict:
    return {"items": [service.to_dict(db, t) for t in service.list_mine(db, p.user_id)]}


@router.get("/tickets/{ticket_id}")
def view(ticket_id: str, p: MemberHuman, db: Session = Depends(get_db)) -> dict:
    return service.to_dict(db, service.get_mine(db, p.user_id, ticket_id), with_messages=True)


@router.post("/tickets/{ticket_id}/reply")
def reply(ticket_id: str, body: ReplyIn, p: MemberHuman, db: Session = Depends(get_db)) -> dict:
    return service.to_dict(db, service.member_reply(db, p.user_id, ticket_id, body.body), with_messages=True)


@router.post("/tickets/{ticket_id}/close")
def close(ticket_id: str, p: MemberHuman, db: Session = Depends(get_db)) -> dict:
    return service.to_dict(db, service.member_close(db, p.user_id, ticket_id))


@router.get("/queue")
def staff_queue(status: Status | None = "open", category: QueueCategory | None = None,
                p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    items = service.staff_queue(db, status, category)
    staffaudit.record(db, p, "support.queue_view", [i.get("user_id") for i in items], ("support_queue", status or "all"))
    return {"items": items}


@router.get("/queue/{ticket_id}")
def staff_view(ticket_id: str, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    out = service.to_dict(db, service._get(db, ticket_id), staff=True, with_messages=True)
    staffaudit.record(db, p, "support.ticket_view", [out.get("user_id")], ("support_ticket", ticket_id))
    return out


@router.post("/queue/{ticket_id}/reply")
def staff_reply(ticket_id: str, body: StaffReplyIn, p: Principal = Depends(staffaudit.staff_human),
                db: Session = Depends(get_db)) -> dict:
    t = service.staff_reply(db, p.user_id, ticket_id, body.body, body.status)
    staffaudit.record(db, p, "support.reply", [t.user_id], ("support_ticket", ticket_id))
    return service.to_dict(db, t, staff=True, with_messages=True)


@router.post("/queue/{ticket_id}/messages/{message_id}/resend")
def staff_resend(ticket_id: str, message_id: str, p: Principal = Depends(staffaudit.staff_human),
                 db: Session = Depends(get_db)) -> dict:
    """Send an e-mailed reply again after it failed (409 when it did not). Same message, same Message-ID."""
    t = service.resend_reply(db, ticket_id, message_id)
    staffaudit.record(db, p, "support.reply_resend", [t.user_id], ("support_ticket", ticket_id))
    return service.to_dict(db, t, staff=True, with_messages=True)


@router.post("/queue/{ticket_id}/status")
def staff_status(ticket_id: str, body: StatusIn, p: Principal = Depends(staffaudit.staff_human),
                 db: Session = Depends(get_db)) -> dict:
    out = service.to_dict(db, service.set_status(db, ticket_id, body.status), staff=True)
    staffaudit.record(db, p, "support.status", [out.get("user_id")], ("support_ticket", ticket_id), body.status)
    return out
