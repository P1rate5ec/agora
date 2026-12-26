from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import CODE
from agora.modules.staffaudit import api as staffaudit

from . import reading, upkeep
from . import service as svc
from .models import PMCheckin, PMFeedback, PMOptIn, PMPilot

router = APIRouter(prefix="/pilotmatch", tags=["pilotmatch"])

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=10_000)]
Hours = Annotated[float, Field(ge=0, le=10_000, allow_inf_nan=False)]


class OffersIn(BaseModel):
    free_access: bool = False
    coauthorship: bool = False
    payment_minor: int = Field(0, ge=0, le=10_000_000)  # USD cents, one lab
    support: str = Field(default="", max_length=500)


class DataTermsIn(BaseModel):
    where_data_stays: str = Field(default="", max_length=1000)
    evaluation: str = Field("none", max_length=CODE)


class PilotIn(BaseModel):
    title: str = Field(max_length=300)
    tool_description: str = Field(max_length=5000)
    field: str = Field(default="", max_length=200)
    method: str = Field(default="", max_length=200)
    requirements: str = Field(default="", max_length=3000)
    time_needed: str = Field(default="", max_length=200)
    offers: OffersIn = Field(default_factory=OffersIn)
    data_terms: DataTermsIn = Field(default_factory=DataTermsIn)
    target_labs: int = Field(5, ge=1, le=20)
    window_start: datetime | None = None
    window_end: datetime | None = None


class OptInIn(BaseModel):
    enabled: bool = True
    monthly_cap: int = Field(2, ge=0, le=10)


class AcceptIn(BaseModel):
    accept_terms: bool


class CheckinIn(BaseModel):
    status: str = Field(max_length=CODE)
    hours_spent: Hours = 0.0
    note: str = Field(default="", max_length=2000)


class FeedbackIn(BaseModel):
    outcome: str = Field(max_length=CODE)
    time_saved_hours: Hours = 0.0
    blockers: str = Field(default="", max_length=2000)
    comments: str = Field(default="", max_length=4000)
    publish_verdict: bool = False
    verdict_text: str = Field(default="", max_length=400)


@router.put("/groups/{group_id}/optin")
def put_optin(group_id: str, body: OptInIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    r = svc.set_optin(db, p.user_id, group_id, body.enabled, body.monthly_cap)
    return {"group_id": r.group_id, "enabled": r.enabled, "monthly_cap": r.monthly_cap}


@router.get("/groups/{group_id}/optin")
def get_optin(group_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    groups.require_member(db, group_id, p.user_id)
    r = db.execute(select(PMOptIn).where(PMOptIn.group_id == group_id)).scalar_one_or_none()
    return {"group_id": group_id, "enabled": bool(r and r.enabled), "monthly_cap": r.monthly_cap if r else 2}


@router.get("/options")
def options(p: Principal = Depends(get_principal)) -> dict:
    """What a pilot may offer on this server now (payment, ways to check results)."""
    return svc.options()


@router.get("/groups")
def labs(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return reading.my_labs(db, p.user_id)


@router.get("/metrics")
def metrics(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    """Staff: counts only, no ids and no text."""
    return upkeep.metrics(db)


@router.post("/pilots", status_code=201)
def create(body: PilotIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return reading.maker_views(db, [svc.create_pilot(db, p.user_id, body.model_dump())])[0]


@router.get("/pilots/mine")
def mine(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
         limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    rows = db.scalars(select(PMPilot).where(PMPilot.maker_id == p.user_id)
                      .order_by(PMPilot.created_at.desc(), PMPilot.id).limit(limit).offset(offset))
    return reading.maker_views(db, list(rows))


@router.get("/pilots/{pilot_id}")
def get_pilot(pilot_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return reading.maker_views(db, [svc.own_pilot(db, pilot_id, p.user_id)])[0]


@router.put("/pilots/{pilot_id}")
def update(pilot_id: str, body: PilotIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return reading.maker_views(db, [svc.update_pilot(db, pilot_id, p.user_id, body.model_dump())])[0]


@router.post("/pilots/{pilot_id}/open")
def open_(pilot_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    pilot = svc.own_pilot(db, pilot_id, p.user_id, lock=True)
    svc.open_pilot(db, pilot)
    return reading.maker_views(db, [pilot])[0]


@router.post("/pilots/{pilot_id}/close")
def close(pilot_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    pilot = svc.close_pilot(db, svc.own_pilot(db, pilot_id, p.user_id, lock=True))
    return reading.maker_views(db, [pilot])[0]


@router.get("/pilots/{pilot_id}/verdicts")
def pilot_verdicts(pilot_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    pilot = svc.get_pilot(db, pilot_id)
    if pilot.maker_id != p.user_id and (pilot.status == "draft" or svc.mod().is_blocked(db, pilot.maker_id, p.user_id)):
        raise NotFound("pilot not found")
    return reading.verdicts(db, p.user_id, pilot_id)


@router.get("/verdicts")
def verdicts(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
             limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return reading.verdicts(db, p.user_id, None, limit, offset)


@router.get("/inbox")
def inbox(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
          limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return reading.inbox(db, p.user_id, limit, offset)


@router.get("/invites/{invite_id}")
def get_invite(invite_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return reading.invite_view(db, invite_id, p.user_id)


@router.post("/invites/{invite_id}/accept")
def accept(invite_id: str, body: AcceptIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    inv = svc.accept(db, p.user_id, invite_id, body.accept_terms)
    return {"invite_id": inv.id, "status": inv.status, "agreement": inv.agreement, "escrow_deal_id": inv.escrow_deal_id}


@router.post("/invites/{invite_id}/decline")
def decline(invite_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return {"invite_id": invite_id, "status": svc.decline(db, p.user_id, invite_id).status}


@router.post("/invites/{invite_id}/checkins", status_code=201)
def add_checkin(invite_id: str, body: CheckinIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    c = svc.checkin(db, p.user_id, invite_id, body.status, body.hours_spent, body.note)
    return {"id": c.id, "status": c.status}


@router.get("/invites/{invite_id}/checkins")
def list_checkins(invite_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    svc.invite_for_member(db, invite_id, p.user_id)
    rows = db.execute(select(PMCheckin).where(PMCheckin.invite_id == invite_id)
                      .order_by(PMCheckin.created_at.desc()).limit(reading.MAX_CHECKINS)).scalars().all()
    return [reading.checkin_view(c) for c in reversed(rows)]


@router.post("/invites/{invite_id}/feedback")
def feedback(invite_id: str, body: FeedbackIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return reading.feedback_view(svc.submit_feedback(db, p.user_id, invite_id, body.model_dump()))


@router.get("/invites/{invite_id}/feedback")
def get_feedback(invite_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict | None:
    svc.invite_for_member(db, invite_id, p.user_id)
    fb = db.execute(select(PMFeedback).where(PMFeedback.invite_id == invite_id)).scalar_one_or_none()
    return reading.feedback_view(fb) if fb else None
