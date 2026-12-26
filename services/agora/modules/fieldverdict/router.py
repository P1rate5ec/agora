"""Field Verdict routes. The leaderboard is public; everything else needs a member. Judging is for people only."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal
from agora.core.crypto import seal_secret
from agora.core.db import get_db
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.fieldlimits import CODE, HASH, ITEMS
from agora.modules.account.api import MemberHuman
from agora.modules.staffaudit import api as staffaudit

from . import boards, collecting, service, voting
from .models import FVModel, Matchup, Question
from .runners import check_provider, problem

router = APIRouter(prefix="/fieldverdict", tags=["fieldverdict"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Admin = Annotated[Principal, Depends(staffaudit.admin_human)]


class ModelIn(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    vendor: str = Field(min_length=1, max_length=120)
    vendor_domains: list[Annotated[str, Field(max_length=253)]] = Field(default_factory=list, max_length=ITEMS)
    provider: str = Field("builtin:standard", max_length=CODE)
    zero_retention: bool = False
    api_style: Literal["openai", "anthropic"] = "openai"
    base_url: str = Field("", max_length=300)
    model_name: str = Field("", max_length=120)
    api_key: str = Field("", max_length=HASH, json_schema_extra={"writeOnly": True})


class ModelPatch(BaseModel):
    active: bool | None = None
    zero_retention: bool | None = None


class QuestionIn(BaseModel):
    field: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=8000)
    is_gold: bool = False
    decoy: str = Field("", max_length=8000)


class ConflictIn(BaseModel):
    vendor: str = Field(min_length=1, max_length=120)


class VoteIn(BaseModel):
    choice: Literal["A", "B", "tie"]


class SkipIn(BaseModel):
    reason: Literal["cannot_judge", "unclear", "identifies_someone"]


# ---- taking part ----
def _me(db: Session, user_id: str) -> dict:
    fields = sorted(service.verified_fields(db, user_id))
    voted = dict(db.execute(select(Matchup.field, func.count(Matchup.id)).where(
        Matchup.voter_id == user_id, Matchup.status == "voted").group_by(Matchup.field)).all())
    live = dict(db.execute(select(Question.field, func.count(Question.id)).where(
        Question.status == "active", Question.field.in_(fields)).group_by(Question.field)).all())
    return {"verified_fields": fields, "conflicted_vendors": sorted(service.conflicted_vendors(db, user_id)),
            "conflicts": service.conflict_list(db, user_id), "left_today": voting.left_today(db, user_id),
            "fields": [{"field": f, "your_votes": voted.get(f, 0), "live_questions": live.get(f, 0)} for f in fields]}


@router.get("/me")
def me_info(db: DB, me: Me) -> dict:
    return _me(db, me.user_id)


@router.get("/vendors")
def list_vendors(db: DB, _: Me) -> list[str]:
    """Makers whose models take part (to declare a conflict of interest)."""
    return service.vendors(db)


@router.post("/conflicts")
def declare(body: ConflictIn, db: DB, me: MemberHuman) -> dict:
    service.declare_conflict(db, me.user_id, body.vendor)
    return _me(db, me.user_id)


@router.post("/conflicts/withdraw")
def withdraw(body: ConflictIn, db: DB, me: MemberHuman) -> dict:
    """The conflict still binds for 90 days."""
    service.withdraw_conflict(db, me.user_id, body.vendor)
    return _me(db, me.user_id)


@router.post("/questions")
def contribute(body: QuestionIn, db: DB, me: MemberHuman) -> dict:
    return service.question_dict(service.contribute(db, me.user_id, body.field, body.text, body.is_gold, body.decoy))


@router.get("/questions/mine")
def my_questions(db: DB, me: MemberHuman) -> list[dict]:
    return service.my_questions(db, me.user_id)


@router.post("/questions/{qid}/retire")
def retire(qid: str, db: DB, me: MemberHuman) -> dict:
    q = service.own_question(db, me.user_id, qid)
    service.end_question(db, q)
    return {"id": q.id, "status": q.status}


@router.delete("/questions/{qid}")
def erase(qid: str, db: DB, me: MemberHuman) -> dict:
    """Retire the question and erase its text and the models' answers."""
    service.erase_question(db, service.own_question(db, me.user_id, qid))
    return {"deleted": True}


# ---- judging ----
@router.get("/fields/{field}/matchup")
def matchup(field: str, db: DB, me: MemberHuman, include_own: bool = False) -> dict:
    """`include_own` also offers your own questions; votes on those never count."""
    return voting.next_matchup(db, me.user_id, field, include_own)


@router.post("/matchups/{mid}/vote")
def vote(mid: str, body: VoteIn, db: DB, me: MemberHuman) -> dict:
    mu = voting.vote(db, me.user_id, mid, body.choice)
    return {"matchup_id": mu.id, "choice": mu.choice, "left_today": voting.left_today(db, me.user_id)}


@router.post("/matchups/{mid}/skip")
def skip(mid: str, body: SkipIn, db: DB, me: MemberHuman) -> dict:
    mu = voting.skip(db, me.user_id, mid, body.reason)
    return {"matchup_id": mu.id, "status": mu.status, "left_today": voting.left_today(db, me.user_id)}


# ---- the ranking (public) ----
@router.get("/leaderboard")
def leaderboards(db: DB) -> list[dict]:
    return boards.fields(db)


@router.get("/leaderboard/{field}")
def leaderboard(field: str, db: DB) -> dict:
    return boards.leaderboard(db, field)


# ---- staff ----
def _model(m: FVModel) -> dict:
    return {"id": m.id, "label": m.label, "vendor": m.vendor, "zero_retention": m.zero_retention, "active": m.active,
            "provider": m.provider, "has_key": bool(m.secret), "problem": problem(m)}


@router.get("/admin/models")
def list_models(db: DB, _: Admin) -> dict:
    """Admin: the models taking part and how many live questions each field has (never the question text)."""
    models = db.scalars(select(FVModel).order_by(FVModel.label))
    fields = db.execute(select(Question.field, func.count()).where(Question.status == "active")
                        .group_by(Question.field).order_by(Question.field)).all()
    return {"models": [_model(m) for m in models], "fields": [{"field": f, "active_questions": int(n)} for f, n in fields],
            "collections": collecting.collections(db)}


@router.post("/admin/models")
def add_model(body: ModelIn, db: DB, p: Admin) -> dict:
    check_provider(body.provider)
    label = body.label.strip()
    if not label or not service.vendor_key(body.vendor):
        raise BadRequest("give the model and its maker a name")
    if db.scalar(select(FVModel.id).where(func.lower(FVModel.label) == label.lower())):
        raise Conflict("a model with this name already takes part")
    m = FVModel(label=label, vendor=body.vendor.strip(), vendor_domains=body.vendor_domains, provider=body.provider,
                zero_retention=body.zero_retention)
    if body.provider == "endpoint":
        from agora.modules.houseexam import api as houseexam

        if not body.model_name.strip():
            raise BadRequest("a model reached through its maker's API needs the maker's name for the model")
        key = body.api_key.strip()
        if any(ord(c) < 33 or ord(c) > 126 for c in key):
            raise BadRequest("the access key has characters a key cannot have")
        m.api_style, m.model_name = body.api_style, body.model_name.strip()
        m.base_url = houseexam.clean_endpoint_url(body.base_url)
        m.secret = seal_secret(key) if key else ""
    db.add(m)
    db.flush()
    staffaudit.record(db, p, "fieldverdict.add_model", (), ("fieldverdict_model", m.id))
    return _model(m)


@router.patch("/admin/models/{model_id}")
def change_model(model_id: str, body: ModelPatch, db: DB, p: Admin) -> dict:
    """Pause a model (it leaves the ranking and new match-ups) or correct what its maker's terms say."""
    m = db.get(FVModel, model_id)
    if m is None:
        raise NotFound("model not found")
    if body.active is not None:
        m.active = body.active
    if body.zero_retention is not None:
        m.zero_retention = body.zero_retention
    db.flush()
    staffaudit.record(db, p, "fieldverdict.change_model", (), ("fieldverdict_model", m.id))
    return _model(m)


@router.post("/admin/fields/{field}/collect")
def collect(field: str, db: DB, p: Admin) -> dict:
    staffaudit.record(db, p, "fieldverdict.collect", (), ("fieldverdict_field", service.norm_field(field)[:60]))
    return collecting.request_collection(db, field, p.user_id)


@router.post("/admin/rotate")
def rotate(db: DB, p: Admin) -> dict:
    staffaudit.record(db, p, "fieldverdict.rotate", (), ("fieldverdict", None))
    return {"retired": service.retire_due(db)}
