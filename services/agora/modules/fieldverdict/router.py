from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, NotFound
from agora.fieldlimits import CODE, ITEMS, NAME, TEXT, Text
from agora.modules.staffaudit import api as staffaudit

from . import service
from .models import FVModel, Question

router = APIRouter(prefix="/fieldverdict", tags=["fieldverdict"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_human)]
Admin = Annotated[Principal, Depends(staffaudit.admin_human)]


class ModelIn(BaseModel):
    label: str = Field(max_length=NAME)
    vendor: str = Field(max_length=TEXT)
    vendor_domains: list[Text] = Field(default_factory=list, max_length=ITEMS)
    provider: str = Field("fake", max_length=CODE)
    zero_retention: bool = False


class QuestionIn(BaseModel):
    field: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=8000)
    is_gold: bool = False
    decoy: str = Field("", max_length=TEXT)


class ConflictIn(BaseModel):
    vendor: str = Field(min_length=1, max_length=120)


class VoteIn(BaseModel):
    choice: str = Field(max_length=TEXT)


@router.get("/me")
def me_info(db: DB, me: Me) -> dict:
    return {"verified_fields": sorted(service.verified_fields(db, me.user_id)),
            "conflicted_vendors": sorted(service.conflicted_vendors(db, me.user_id))}


@router.post("/conflicts")
def declare(body: ConflictIn, db: DB, me: Human) -> dict:
    service.declare_conflict(db, me.user_id, body.vendor)
    return {"conflicted_vendors": sorted(service.conflicted_vendors(db, me.user_id))}


@router.post("/questions")
def contribute(body: QuestionIn, db: DB, me: Human) -> dict:
    q = service.contribute(db, me.user_id, body.field, body.text, body.is_gold, body.decoy)
    return {"id": q.id, "field": q.field, "status": q.status, "retire_at": q.retire_at.isoformat(), "is_gold": q.is_gold}


@router.get("/questions/mine")
def my_questions(db: DB, me: Me) -> list[dict]:
    rows = db.execute(select(Question).where(Question.owner_id == me.user_id)).scalars()
    return [{"id": q.id, "field": q.field, "status": q.status, "is_gold": q.is_gold,
             "text": service._dec(q.nonce, q.ciphertext, q.id)} for q in rows]


@router.post("/questions/{qid}/retire")
def retire(qid: str, db: DB, me: Me) -> dict:
    q = db.get(Question, qid)
    if q is None or q.owner_id != me.user_id:
        raise NotFound("question not found")
    q.status = "retired"
    return {"id": q.id, "status": q.status}


@router.get("/fields/{field}/matchup")
def matchup(field: str, db: DB, me: Human, include_own: bool = False) -> dict:
    return service.next_matchup(db, me.user_id, field, include_own)


@router.post("/matchups/{mid}/vote")
def vote(mid: str, body: VoteIn, db: DB, me: Human) -> dict:
    mu = service.vote(db, me.user_id, mid, body.choice)
    return {"matchup_id": mu.id, "choice": mu.choice}


@router.get("/leaderboard/{field}")
def leaderboard(field: str, db: DB) -> dict:
    return service.leaderboard(db, field)


@router.get("/admin/models")
def list_models(db: DB, _: Admin) -> dict:
    """Admin: the models taking part and how many live questions each field has (never the question text)."""
    models = db.scalars(select(FVModel).order_by(FVModel.label))
    fields = db.execute(select(Question.field, func.count()).where(Question.status == "active")
                        .group_by(Question.field).order_by(Question.field)).all()
    return {"models": [{"id": m.id, "label": m.label, "vendor": m.vendor, "zero_retention": m.zero_retention,
                        "active": m.active} for m in models],
            "fields": [{"field": f, "active_questions": int(n)} for f, n in fields]}


@router.post("/admin/models")
def add_model(body: ModelIn, db: DB, p: Admin) -> dict:
    from agora.core.config import get_settings

    from .runners import is_fake

    if is_fake(body.provider) and get_settings().is_production:
        raise BadRequest("fake model providers are for dev and tests only; use builtin:<tier> or llm[:<tier>]")
    m = FVModel(**body.model_dump())
    db.add(m)
    db.flush()
    staffaudit.record(db, p, "fieldverdict.add_model", (), ("fieldverdict_model", m.id))
    return {"id": m.id, "label": m.label, "vendor": m.vendor}


@router.post("/admin/fields/{field}/collect")
def collect(field: str, db: DB, p: Admin) -> dict:
    staffaudit.record(db, p, "fieldverdict.collect", (), ("fieldverdict_field", field))
    return {"answers_created": service.collect_answers(db, field)}


@router.post("/admin/rotate")
def rotate(db: DB, p: Admin) -> dict:
    staffaudit.record(db, p, "fieldverdict.rotate", (), ("fieldverdict", None))
    return {"retired": service.retire_due(db)}
