from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_member_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import HASH, ID, LINE, ROWS
from agora.modules.staffaudit import api as staffaudit

from . import matches, normalise, service
from .models import AnomalyEntry, AnomalyMatch

router = APIRouter(prefix="/anomaly", tags=["anomaly"])
DB = Annotated[Session, Depends(get_db)]
Human = Annotated[Principal, Depends(require_member_human)]  # reading too: a drawer is private to people

Coded = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{20}$")]
Facet = Literal["system", "method", "quantity", "observed", "conditions", "also"]
Number = Annotated[float, Field(allow_inf_nan=False)]


class SizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ratio: float | None = Field(None, ge=0, le=1000, allow_inf_nan=False)
    dim: str | None = Field(None, max_length=30)
    value: float | None = Field(None, ge=0, allow_inf_nan=False)


class SignatureIn(BaseModel):
    """What the browser sends for a "scrambled words only" entry (signature.py; web/src/lib/anomaly/signature.ts)."""
    model_config = ConfigDict(extra="forbid")
    version: int
    direction: Literal["up", "down", "appeared", "missing", "flat", "shifted", "unstable", "other"]
    words: dict[Facet, Annotated[list[Coded], Field(max_length=400)]]
    names: list[Coded] = Field(default_factory=list, max_length=60)
    agents: list[Coded] = Field(default_factory=list, max_length=400)
    points: int = Field(0, ge=-1, le=1)
    turned: Literal["", "reciprocal", "opposite"] = ""
    size: SizeIn = Field(default_factory=SizeIn)
    numbers: dict[Annotated[str, Field(max_length=30)], Annotated[list[Number], Field(max_length=50)]] = Field(default_factory=dict, max_length=30)


class Facts(BaseModel):
    label: str = Field(default="", max_length=120)
    system: str = Field(default="", max_length=300)
    method: str = Field(default="", max_length=300)
    quantity: str = Field(default="", max_length=300)
    other_names: str = Field(default="", max_length=300)
    conditions: str = Field(default="", max_length=2000)
    expected: str = Field(default="", max_length=2000)
    observed: str = Field(default="", max_length=2000)
    magnitude: str = Field(default="", max_length=200)
    direction: str = Field(default="", max_length=100)
    free_text: str = Field(default="", max_length=10000)
    group_id: str | None = Field(None, max_length=ID)
    seek_match: bool = True
    compare_meaning: bool = False
    signature: SignatureIn | None = None
    sha256: str | None = Field(None, max_length=HASH)
    vector: list[Number] | None = Field(None, max_length=ROWS)
    embedder: str | None = Field(None, max_length=160)


class EntryIn(Facts):
    mode: Literal["server", "hash_only"] = "server"
    tags: list[Annotated[str, Field(max_length=100)]] = Field(default_factory=list, max_length=20)


class EntryPatch(Facts):
    """Only the fields that are sent change."""


class ConsentIn(BaseModel):
    consent: bool


class ShareIn(BaseModel):
    share: bool


class ReportIn(BaseModel):
    reason: Literal["spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other"]
    details: str = Field(default="", max_length=LINE // 4)


def _entry(db: Session, entry_id: str, p: Principal) -> AnomalyEntry:
    e = db.get(AnomalyEntry, entry_id)
    if e is None or e.status != "active" or not service.can_view(db, e, p.user_id):
        raise NotFound("entry not found")
    return e


def _own(db: Session, entry_id: str, p: Principal, what: str) -> AnomalyEntry:
    e = _entry(db, entry_id, p)
    if e.creator_id != p.user_id:
        raise HTTPException(status_code=403, detail=f"Only the person who logged this can {what} it.")
    return e


def _match(db: Session, match_id: str, p: Principal, lock: bool = False) -> AnomalyMatch:
    m = db.get(AnomalyMatch, match_id)
    if m is None or p.user_id not in (m.user_a, m.user_b):
        raise NotFound("match not found")
    if lock:  # both sides may answer at the same moment
        db.refresh(m, with_for_update=True)
    return m


def _data(body: Facts, **kw: Any) -> dict[str, Any]:
    d = body.model_dump(**kw)
    if d.get("signature"):
        d["signature"]["size"] = {k: v for k, v in d["signature"]["size"].items() if v is not None}
    return d


@router.get("/options")
def get_options(p: Human, db: DB) -> dict:
    return service.options(db)


@router.get("/vocabulary")
def get_vocabulary(p: Human) -> dict:
    """The word lists, so that the browser can prepare a scrambled entry itself."""
    return normalise.vocabulary()


@router.post("/entries", status_code=201)
def create_entry(body: EntryIn, p: Human, db: DB) -> dict:
    try:
        e = service.create(db, p.user_id, _data(body))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return service.entry_dict(db, e, p.user_id)


@router.get("/entries")
def my_entries(p: Human, db: DB) -> list[dict]:
    from agora.core.groups import groups_of

    gids = [g.id for g in groups_of(db, p.user_id)]
    rows = db.execute(select(AnomalyEntry).where(AnomalyEntry.status == "active", or_(
        AnomalyEntry.creator_id == p.user_id, AnomalyEntry.group_id.in_(gids))).order_by(AnomalyEntry.created_at.desc())).scalars()
    return [service.entry_dict(db, e, p.user_id) for e in rows]


@router.get("/entries/{entry_id}")
def get_entry(entry_id: str, p: Human, db: DB) -> dict:
    return service.entry_dict(db, _entry(db, entry_id, p), p.user_id)


@router.patch("/entries/{entry_id}")
def change_entry(entry_id: str, body: EntryPatch, p: Human, db: DB) -> dict:
    e = _own(db, entry_id, p, "change")
    try:
        service.update(db, e, _data(body, exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return service.entry_dict(db, e, p.user_id)


@router.delete("/entries/{entry_id}")
def delete_entry(entry_id: str, p: Human, db: DB) -> dict:
    service.delete(db, _own(db, entry_id, p, "delete"))
    return {"ok": True}


@router.get("/matches")
def my_matches(p: Human, db: DB) -> list[dict]:
    return matches.mine(db, p.user_id)


@router.get("/matches/{match_id}")
def get_match(match_id: str, p: Human, db: DB) -> dict:
    return matches.view(db, _match(db, match_id, p), p.user_id)


@router.post("/matches/{match_id}/consent")
def consent(match_id: str, body: ConsentIn, p: Human, db: DB) -> dict:
    """Step 1: may we show each other our pen names?"""
    m = _match(db, match_id, p, lock=True)
    try:
        matches.consent(db, m, p.user_id, body.consent)
    except LookupError as exc:
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    return matches.view(db, m, p.user_id)


@router.post("/matches/{match_id}/share-name")
def share_name(match_id: str, body: ShareIn, p: Human, db: DB) -> dict:
    """Step 2: names are shown, and a connect request is sent, only when both have asked for it."""
    m = _match(db, match_id, p, lock=True)
    try:
        matches.share_name(db, m, p.user_id, body.share)
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return matches.view(db, m, p.user_id)


@router.post("/matches/{match_id}/end")
def end_match(match_id: str, p: Human, db: DB) -> dict:
    m = _match(db, match_id, p, lock=True)
    try:
        matches.end(db, m, p.user_id)
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return matches.view(db, m, p.user_id)


@router.post("/matches/{match_id}/report")
def report_match(match_id: str, body: ReportIn, p: Human, db: DB) -> dict:
    try:
        matches.report(db, _match(db, match_id, p), p.user_id, body.reason, body.details)
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True}


@router.post("/jobs/find-matches")
def run_job(p: Annotated[Principal, Depends(staffaudit.admin_human)], db: DB) -> dict:
    staffaudit.record(db, p, "anomaly.find_matches", (), ("anomaly", None))
    return {"new_matches": matches.find_matches(db)}
