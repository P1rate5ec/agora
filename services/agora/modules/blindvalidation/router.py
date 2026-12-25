"""Blind Validation routes (flag AGORA_FLAG_BLINDVALIDATION, off by default: service agreements need legal review).
Every action needs an adult human: a study is an agreement to do work, paid or not. AI agents may only read."""
from __future__ import annotations

import base64
import os
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal
from agora.core.db import get_db
from agora.core.errors import BadRequest
from agora.fieldlimits import BLOB, CODE, HASH, ID, LINE
from agora.modules.account.api import AdultHuman

from . import lifecycle, opening, people, service, views
from .common import aware, get_study


def _enabled() -> None:
    if os.environ.get("AGORA_FLAG_BLINDVALIDATION", "0") != "1":
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(prefix="/blindvalidation", tags=["blindvalidation"], dependencies=[Depends(_enabled)])
Anyone = Annotated[Principal, Depends(get_principal)]
DB = Annotated[Session, Depends(get_db)]


class StudyIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    field: str = Field("", max_length=100)
    price_minor: int = Field(0, ge=0, le=service.MAX_PRICE_MINOR)  # 0 = unpaid
    currency: str = Field("USD", max_length=CODE)
    result_deadline: datetime | None = None
    agree_publication: StrictBool = Field(description="The outcome is published whatever it is")


class PayloadIn(BaseModel):
    payload_b64: str = Field(min_length=1, max_length=BLOB)


class PredictionIn(PayloadIn):
    custody: Literal["agora", "team"] = "agora"
    commitment: str | None = Field(None, max_length=HASH)


class LabIn(BaseModel):
    lab_id: str = Field(min_length=1, max_length=ID)


class AcceptIn(BaseModel):
    agree_publication: StrictBool
    independent: StrictBool = Field(description="No stake in the outcome")


class AgreeIn(BaseModel):
    protocol_sha256: str = Field(max_length=HASH)
    result_deadline: datetime | None = Field(None, description="The date the lab read; refused when it changed since")


class NoteIn(BaseModel):
    note: str = Field(min_length=1, max_length=LINE)


class DeadlineIn(BaseModel):
    result_deadline: datetime


class ResultIn(PayloadIn):
    protocol_sha256: str = Field(max_length=HASH)


class OpenIn(BaseModel):
    key_b64: str = Field(max_length=HASH)


class ReadingIn(BaseModel):
    reading: Literal["held", "did_not_hold", "unclear"]
    note: str = Field("", max_length=LINE)


@router.get("/options")
def options(p: Anyone) -> dict:
    return views.options()


@router.get("/studies")
def mine(p: Anyone, db: DB) -> list[dict]:
    return views.my_studies(db, p.user_id)


@router.post("/studies")
def create(body: StudyIn, p: AdultHuman, db: DB) -> dict:
    if not body.agree_publication:
        raise BadRequest("a study needs your agreement that its outcome is published whatever it is")
    s = service.create(db, p.user_id, body.title, body.field, body.price_minor, body.currency, body.result_deadline,
                       agree_publication=True)
    return views.detail(db, s, p.user_id)


@router.get("/studies/{study_id}")
def get(study_id: str, p: Anyone, db: DB) -> dict:
    return views.detail(db, get_study(db, study_id, p.user_id), p.user_id)


@router.post("/studies/{study_id}/prediction")
def prediction(study_id: str, body: PredictionIn, p: AdultHuman, db: DB) -> dict:
    s = service.seal_prediction(db, study_id, p.user_id, body.payload_b64, body.custody, body.commitment)
    return views.detail(db, s, p.user_id)


@router.get("/studies/{study_id}/lab-candidates")
def lab_candidates(study_id: str, p: AdultHuman, db: DB, q: Annotated[str, Query(max_length=100)] = "") -> dict:
    s = service.as_role(db, study_id, p.user_id, "team", "only the team looks for a lab")
    service.expect(s, "prediction_sealed")
    service.limit(db, p.user_id, "lab_search", 120, 3600)
    return people.candidates(db, s, q)


@router.post("/studies/{study_id}/lab")
def invite(study_id: str, body: LabIn, p: AdultHuman, db: DB) -> dict:
    return views.detail(db, service.invite_lab(db, study_id, p.user_id, body.lab_id), p.user_id)


@router.post("/studies/{study_id}/lab/accept")
def accept(study_id: str, body: AcceptIn, p: AdultHuman, db: DB) -> dict:
    if not (body.agree_publication and body.independent):
        raise BadRequest("to accept, confirm that you have no stake in the outcome and that it is published whatever it is")
    return views.detail(db, service.lab_accept(db, study_id, p.user_id, agree_publication=True), p.user_id)


@router.post("/studies/{study_id}/lab/decline")
def decline(study_id: str, p: AdultHuman, db: DB) -> dict:
    lifecycle.lab_decline(db, study_id, p.user_id)
    return {"id": study_id, "left": True}


@router.post("/studies/{study_id}/lab/withdraw-invitation")
def withdraw_invitation(study_id: str, p: AdultHuman, db: DB) -> dict:
    return views.detail(db, lifecycle.withdraw_invitation(db, study_id, p.user_id), p.user_id)


@router.post("/studies/{study_id}/lab/withdraw")
def lab_withdraw(study_id: str, body: NoteIn, p: AdultHuman, db: DB) -> dict:
    lifecycle.lab_withdraw(db, study_id, p.user_id, body.note)
    return {"id": study_id, "left": True}


@router.post("/studies/{study_id}/cancel")
def cancel(study_id: str, p: AdultHuman, db: DB) -> dict:
    return views.detail(db, lifecycle.cancel(db, study_id, p.user_id), p.user_id)


@router.post("/studies/{study_id}/deadline")
def deadline(study_id: str, body: DeadlineIn, p: AdultHuman, db: DB) -> dict:
    return views.detail(db, service.set_deadline(db, study_id, p.user_id, body.result_deadline), p.user_id)


@router.post("/studies/{study_id}/protocol")
def protocol(study_id: str, body: PayloadIn, p: AdultHuman, db: DB) -> dict:
    return views.detail(db, service.seal_protocol(db, study_id, p.user_id, body.payload_b64), p.user_id)


@router.get("/studies/{study_id}/protocol")
def read_protocol(study_id: str, p: Anyone, db: DB) -> dict:
    return {"protocol_b64": base64.b64encode(service.protocol_text(db, study_id, p.user_id)).decode()}


@router.post("/studies/{study_id}/protocol/agree")
def agree(study_id: str, body: AgreeIn, p: AdultHuman, db: DB) -> dict:
    seen = {"seen_deadline": aware(body.result_deadline)} if "result_deadline" in body.model_fields_set else {}
    return views.detail(db, service.agree_protocol(db, study_id, p.user_id, body.protocol_sha256, **seen), p.user_id)


@router.post("/studies/{study_id}/protocol/request-changes")
def request_changes(study_id: str, body: NoteIn, p: AdultHuman, db: DB) -> dict:
    return views.detail(db, service.request_changes(db, study_id, p.user_id, body.note), p.user_id)


@router.post("/studies/{study_id}/fund")
def fund(study_id: str, p: AdultHuman, db: DB) -> dict:
    return service.fund(db, study_id, p.user_id)


@router.post("/studies/{study_id}/result")
def result(study_id: str, body: ResultIn, p: AdultHuman, db: DB) -> dict:
    s = opening.submit_result(db, study_id, p.user_id, body.payload_b64, body.protocol_sha256)
    return views.detail(db, s, p.user_id)


@router.post("/studies/{study_id}/open")
def open_prediction(study_id: str, body: OpenIn, p: AdultHuman, db: DB) -> dict:
    return views.detail(db, opening.open_prediction(db, study_id, p.user_id, body.key_b64), p.user_id)


@router.get("/studies/{study_id}/opened")
def opened(study_id: str, p: Anyone, db: DB) -> dict:
    return opening.opened_payloads(db, study_id, p.user_id)


@router.post("/studies/{study_id}/reading")
def reading(study_id: str, body: ReadingIn, p: AdultHuman, db: DB) -> dict:
    return views.detail(db, opening.set_reading(db, study_id, p.user_id, body.reading, body.note), p.user_id)


@router.post("/studies/{study_id}/publish")
def publish(study_id: str, p: AdultHuman, db: DB) -> dict:
    return views.detail(db, opening.consent_publish(db, study_id, p.user_id), p.user_id)


@router.get("/public")
def public_list(p: Anyone, db: DB, before: Annotated[str | None, Query(max_length=ID)] = None) -> dict:
    return views.public_list(db, p.user_id, before)


@router.get("/public/{study_id}")
def public(study_id: str, p: Anyone, db: DB) -> dict:
    return views.public_record(db, study_id, p.user_id)
