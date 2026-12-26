from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, ID, URL
from agora.modules.staffaudit import api as staffaudit

from . import board, claims, delivery, profiles
from .models import PARequest

router = APIRouter(prefix="/proam", tags=["proam"])


Skill = Annotated[str, Field(max_length=60)]
Link = Annotated[str, Field(max_length=URL)]


class EquipIn(BaseModel):
    kind: str = Field(max_length=CODE)
    detail: str = Field(default="", max_length=200)


class ProfileIn(BaseModel):
    skills: list[Skill] = Field(default_factory=list, max_length=30)
    equipment: list[EquipIn] = Field(default_factory=list, max_length=30)
    region: str = Field(default="", max_length=40)
    bio: str = Field(default="", max_length=1000)
    visible: bool = True


class RequestIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    kind: str = Field(max_length=CODE)
    specs: str = Field(min_length=10, max_length=10000)
    data_format: dict[str, Any]
    deadline: datetime | None = None
    region: str = Field(default="", max_length=40)
    required_equipment: list[str] = Field(default_factory=list, max_length=10)
    required_skills: list[Skill] = Field(default_factory=list, max_length=10)
    credit_type: str = Field("acknowledgement", max_length=CODE)
    credit_group_id: str | None = Field(None, max_length=ID)
    pay_amount_minor: int | None = Field(default=None, ge=1)
    currency: str = Field(default="USD", max_length=3)
    safety_notes: str = Field(default="", max_length=3000)
    declared_hazards: bool = False
    declared_human_subjects: bool = False
    declared_protected_species: bool = False
    max_takers: int = Field(default=3, ge=1, le=20)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=500)


class DecideIn(BaseModel):
    accept: bool
    note: str = Field(default="", max_length=500)


class SubmitIn(BaseModel):
    metadata: dict[str, Any]
    notes: str = Field(default="", max_length=3000)
    links: list[Link] = Field(default_factory=list, max_length=10)


class DeadlineIn(BaseModel):
    deadline: datetime


Limit = Query(100, ge=1, le=200)
Offset = Query(0, ge=0, le=100_000)


@router.put("/profile")
def put_profile(body: ProfileIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return profiles.profile_view(db, profiles.upsert_profile(db, p.user_id, body.model_dump()))


@router.get("/profile")
def my_profile(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return profiles.visible_profile(db, p.user_id, p.user_id)


@router.get("/profiles/{uid}")
def profile(uid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return profiles.visible_profile(db, uid, p.user_id)


@router.post("/requests", status_code=201)
def create(body: RequestIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return board.view(db, board.create_request(db, p.user_id, body.model_dump()), p.user_id, owner=True)


@router.get("/requests")
def open_requests(region: str = Query("", max_length=40), equipment: str = Query("", max_length=CODE),
                  kind: str = Query("", max_length=CODE), q: str = Query("", max_length=100), limit: int = Limit,
                  offset: int = Offset, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return board.open_for(db, p.user_id, region=region, equipment=equipment, kind=kind, q=q, limit=limit, offset=offset)


@router.get("/requests/mine")
def my_requests(limit: int = Limit, offset: int = Offset, p: Principal = Depends(get_principal),
                db: Session = Depends(get_db)) -> list[dict]:
    return board.mine(db, p.user_id, limit, offset)


@router.get("/requests/{rid}")
def get(rid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return board.view(db, board.visible_request(db, rid, p.user_id), p.user_id)


@router.put("/requests/{rid}")
def edit(rid: str, body: RequestIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return board.view(db, board.edit_request(db, rid, p.user_id, body.model_dump()), p.user_id, owner=True)


@router.post("/requests/{rid}/close")
def close(rid: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return {"status": board.close_request(db, rid, p.user_id).status}


@router.post("/requests/{rid}/deadline")
def deadline(rid: str, body: DeadlineIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return {"status": board.set_deadline(db, rid, p.user_id, body.deadline).status}


@router.get("/requests/{rid}/matches")
def matches(rid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return board.matches(db, board.own_request(db, rid, p.user_id))


@router.get("/requests/{rid}/claims")
def request_claims(rid: str, limit: int = Limit, offset: int = Offset, p: Principal = Depends(get_principal),
                   db: Session = Depends(get_db)) -> list[dict]:
    return claims.for_request(db, board.own_request(db, rid, p.user_id), limit, offset)


@router.get("/requests/{rid}/submissions")
def submissions(rid: str, limit: int = Limit, offset: int = Offset, p: Principal = Depends(get_principal),
                db: Session = Depends(get_db)) -> list[dict]:
    return delivery.for_request(db, board.own_request(db, rid, p.user_id), limit, offset)


@router.post("/requests/{rid}/claim", status_code=201)
def claim(rid: str, body: NoteIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    c = claims.claim(db, rid, p.user_id, body.note)
    return {"claim_id": c.id, "status": c.status}


@router.get("/claims/mine")
def my_claims(limit: int = Limit, offset: int = Offset, p: Principal = Depends(get_principal),
              db: Session = Depends(get_db)) -> list[dict]:
    return claims.mine(db, p.user_id, limit, offset)


@router.post("/claims/{cid}/decide")
def assign(cid: str, body: DecideIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    c = claims.assign(db, cid, p.user_id, body.accept)
    return {"status": c.status, "escrow_deal_id": c.escrow_deal_id}


@router.post("/claims/{cid}/payment-draft")
def payment_draft(cid: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    c = claims.retry_payment(db, cid, p.user_id)
    return {"status": c.status, "escrow_deal_id": c.escrow_deal_id}


@router.post("/claims/{cid}/release")
def release(cid: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return {"status": claims.release(db, cid, p.user_id).status}


@router.post("/claims/{cid}/withdraw")
def withdraw(cid: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return {"status": claims.withdraw(db, cid, p.user_id).status}


@router.post("/claims/{cid}/submissions", status_code=201)
def submit(cid: str, body: SubmitIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    s = delivery.submit(db, cid, p.user_id, body.metadata, body.notes, body.links)
    return {"submission_id": s.id, "status": s.status}


@router.post("/submissions/{sid}/decide")
def decide(sid: str, body: DecideIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    s = delivery.decide(db, sid, p.user_id, body.accept, body.note)
    prof = profiles.profile_of(db, s.user_id)
    return {"status": s.status, "hobbyist_tier": prof.tier if prof else None}


@router.post("/submissions/{sid}/withdraw")
def withdraw_data(sid: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return {"status": delivery.withdraw_data(db, sid, p.user_id).status}


@router.post("/submissions/{sid}/credit")
def retry_credit(sid: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    row = delivery.retry_credit(db, sid, p.user_id)
    return {"recorded": row.ledger_logged, "note": row.note}


@router.get("/review-queue")
def queue(limit: int = Limit, offset: int = Offset, p: Principal = Depends(staffaudit.staff_human),
          db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(PARequest).where(PARequest.status == "pending_review")
                      .order_by(PARequest.created_at, PARequest.id).limit(limit).offset(offset)).scalars().all()
    return staffaudit.audited(db, p, "proam.review_queue", board.views(db, list(rows), p.user_id, owner=True),
                              ("proam_queue", None))


@router.post("/review-queue/{rid}")
def review(rid: str, body: DecideIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    r = board.review(db, rid, p.user_id, body.accept, body.note)
    return staffaudit.audited(db, p, "proam.review", board.view(db, r, p.user_id, owner=True), ("proam_request", rid))
