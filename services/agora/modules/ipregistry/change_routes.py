"""Routes for changes to a title that take several people's yes (included by title_routes.py)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_adult_human
from agora.fieldlimits import ID, ITEMS, Id

from . import changes, optional, views
from . import title_routes as R
from . import titles as TT
from .models import IPChange, IPTitle
from .title_routes import DB, Human, Me, OwnerIn

router = APIRouter()
Adult = Annotated[Principal, Depends(require_adult_human)]  # transfers


class TransferIn(BaseModel):
    to_user_id: str = Field(min_length=1, max_length=ID)
    share_bps: int = Field(ge=1, le=10_000)
    note: str = Field("", max_length=1000)


class AgreeIn(BaseModel):
    acknowledge_disclosure: bool | None = None


class OwnersIn(BaseModel):
    owners: list[OwnerIn] = Field(min_length=1, max_length=ITEMS)
    contributor_ids: list[Id] = Field(default_factory=list, max_length=ITEMS)


@router.get("/changes")
def my_changes(p: Me, db: DB) -> dict:
    """Open changes that need my answer or that I proposed, each with the title as I may see it."""
    rows = db.execute(select(IPChange).where(IPChange.status == "open").order_by(IPChange.created_at.desc())).scalars()
    out = []
    for c in rows:
        t = db.get(IPTitle, c.title_id) if p.user_id in c.needed else None
        if t is not None:
            out.append({**changes.to_dict(db, c, p.user_id), "item": views.title_dict(db, t, p.user_id)})
    return {"changes": out}


def _propose(db: Session, title_id: str, p: Principal, kind: str, payload: dict) -> dict:
    try:
        c = changes.propose(db, R._owned(db, title_id, p), p.user_id, kind, payload)
    except ValueError as exc:
        raise R._bad(exc) from exc
    return changes.to_dict(db, c, p.user_id)


@router.get("/titles/{title_id}/changes")
def title_changes(title_id: str, p: Me, db: DB) -> dict:
    t = R._viewable(db, title_id, p)
    party = TT.is_party(t, p.user_id)
    return {"changes": [changes.to_dict(db, c, p.user_id) for c in changes.changes_of(db, title_id) if party or p.user_id in c.needed]}


@router.post("/titles/{title_id}/transfers")
def propose_transfer(title_id: str, body: TransferIn, p: Adult, db: DB) -> dict:
    """Offer (part of) my share to someone. Nothing moves until they accept."""
    if not optional.may_name(db, p.user_id, body.to_user_id):
        raise HTTPException(status_code=422, detail="you cannot transfer a share to this person")
    return _propose(db, title_id, p, "transfer", body.model_dump())


@router.post("/titles/{title_id}/owners")
def propose_owners(title_id: str, body: OwnersIn, p: Human, db: DB) -> dict:
    t = R._owned(db, title_id, p)
    try:
        R._check_named(db, p, {*body.contributor_ids, *(o.user_id for o in body.owners if o.user_id)}, t)
    except ValueError as exc:
        raise R._bad(exc) from exc
    return _propose(db, title_id, p, "owners", body.model_dump())


@router.post("/changes/{change_id}/agree")
def agree(change_id: str, p: Adult, db: DB, body: AgreeIn | None = None) -> dict:
    """Saying yes to making a title public needs the same acknowledgement as publishing it."""
    try:
        c = changes.agree(db, change_id, p.user_id, body.acknowledge_disclosure if body else None)
        return changes.to_dict(db, c, p.user_id)
    except ValueError as exc:
        raise R._bad(exc) from exc


@router.post("/changes/{change_id}/refuse")
def refuse(change_id: str, p: Human, db: DB) -> dict:
    """Say no to a change, or withdraw one I proposed."""
    return changes.to_dict(db, changes.refuse(db, change_id, p.user_id), p.user_id)
