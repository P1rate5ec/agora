from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human, require_member_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import CODE, ID

from . import service, sheet
from .models import ScoreProposal
from .scorer import SheetRejected, availability
from .view import list_for

router = APIRouter(prefix="/score", tags=["score"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_member_human)]


class FieldIn(BaseModel):
    name: str = Field(max_length=40)
    min: float = 0
    max: float = 1
    decimals: int = Field(2, ge=0, le=sheet.MAX_DECIMALS)


class SchemaIn(BaseModel):
    fields: list[FieldIn] = Field(min_length=1, max_length=sheet.MAX_FIELDS)


class ProposalIn(BaseModel):
    model_group_id: str = Field(max_length=ID)
    data_group_id: str = Field(max_length=ID)
    title: str = Field(min_length=1, max_length=200)
    metrics: list[Annotated[str, Field(max_length=80)]] = Field(min_length=1, max_length=12)
    sheet_schema: SchemaIn
    visibility: str = Field("parties", max_length=CODE)
    price_minor: int = Field(0, ge=0, le=service.MAX_PRICE_MINOR)
    currency: str = Field("USD", max_length=CODE)


class FileIn(BaseModel):
    name: str = Field(max_length=120)
    sha256: str = Field(max_length=64)


class ManifestIn(BaseModel):
    group_id: str = Field(max_length=ID)
    items: list[FileIn] = Field(min_length=1, max_length=service.MAX_FILES)


class SignIn(BaseModel):
    sheet_sha256: str = Field(max_length=64)


def _view(db: Session, p: ScoreProposal, me: Principal) -> dict:
    return service.to_dict(db, p, me.user_id)


@router.get("/info")
def info(me: Me) -> dict:
    """Is there a sealed place to run a score here, and what are the limits?"""
    return {**availability(), "payments": service.payments_available(), "max_fields": sheet.MAX_FIELDS,
            "max_decimals": sheet.MAX_DECIMALS, "max_files": service.MAX_FILES,
            "max_sheets_per_pair": service.max_runs_per_pair(), "max_attempts_per_pair": service.max_attempts_per_pair(),
            "max_file_bytes": _file_limit()}


def _file_limit() -> int:
    from agora.core import http
    from agora.core.config import get_settings

    s = get_settings()
    big = any(p.match("/v1/score/proposals/x/inputs") for p in http.UPLOAD_PATH_PATTERNS)
    return max(s.max_body_bytes, s.upload_max_body_bytes) if big else s.max_body_bytes


@router.post("/proposals")
def propose(body: ProposalIn, db: DB, me: Human) -> dict:
    if body.price_minor > 0:
        require_adult_human(me, db)
    p = service.propose(db, me.user_id, body.model_group_id, body.data_group_id, body.title, body.metrics,
                        body.sheet_schema.model_dump(), body.visibility, body.price_minor, body.currency)
    return _view(db, p, me)


@router.get("/proposals")
def mine(db: DB, me: Me) -> list[dict]:
    return list_for(db, me.user_id)


@router.get("/proposals/{pid}")
def get(pid: str, db: DB, me: Me) -> dict:
    return _view(db, service.get(db, pid, me.user_id), me)


@router.post("/proposals/{pid}/approve")
def approve(pid: str, db: DB, me: Human) -> dict:
    if service.get(db, pid, me.user_id).price_minor > 0:
        require_adult_human(me, db)
    return _view(db, service.approve(db, pid, me.user_id), me)


@router.post("/proposals/{pid}/reject")
def reject(pid: str, db: DB, me: Human) -> dict:
    return _view(db, service.reject(db, pid, me.user_id), me)


@router.post("/proposals/{pid}/manifest")
def manifest(pid: str, body: ManifestIn, db: DB, me: Human) -> dict:
    return _view(db, service.submit_manifest(db, pid, me.user_id, body.group_id,
                                             [i.model_dump() for i in body.items]), me)


@router.post("/proposals/{pid}/inputs")
async def stage_input(pid: str, request: Request, db: DB, me: Human, group_id: str = Query(..., max_length=ID),
                      name: str = Query(..., max_length=120)) -> dict:
    """Raw body = the bytes of a listed file; staged read-only on the ground (model side: /in/a, with the
    scoring entrypoint; data side: /in/b). Forwards to `neutralground.api.stage_input` (which checks the hash)."""
    return await run_in_threadpool(service.stage_input, db, pid, me.user_id, group_id, name, await request.body())


@router.post("/proposals/{pid}/run")
def run(pid: str, db: DB, me: Human) -> Any:
    try:
        return _view(db, service.run(db, pid, me.user_id), me)
    except SheetRejected as exc:  # answered, not raised: the attempt must be kept
        return JSONResponse({"detail": exc.detail}, status_code=409)


@router.post("/proposals/{pid}/sign")
def sign(pid: str, db: DB, me: Human, body: SignIn | None = None) -> dict:
    return _view(db, service.sign(db, pid, me.user_id, body.sheet_sha256 if body else None), me)


@router.post("/proposals/{pid}/wipe")
def wipe(pid: str, db: DB, me: Human) -> dict:
    return _view(db, service.wipe(db, pid, me.user_id), me)


@router.get("/public/{pid}")
def public(pid: str, db: DB) -> dict:
    p = db.get(ScoreProposal, pid)
    if p is None or p.visibility != "public" or not service.released(p):
        raise NotFound("score sheet not found")
    return service.public_dict(p)
