from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.core.models import User
from agora.fieldlimits import CODE, ID
from agora.modules.tripwire.api import exports_open

from . import proof, safety, views
from . import service as svc
from .models import Assist

router = APIRouter(prefix="/assists", tags=["assists"])

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


class GiveIn(BaseModel):
    receiver_id: str = Field(max_length=ID)
    text: str = Field(max_length=2000)
    context_kind: str | None = Field(None, max_length=CODE)
    context_id: str | None = Field(default=None, max_length=200)
    link: str | None = Field(default=None, max_length=500)


class AssistEditIn(BaseModel):
    text: str = Field(max_length=2000)
    context_kind: str | None = Field(None, max_length=CODE)
    link: str | None = Field(default=None, max_length=500)


class RespondIn(BaseModel):
    accept: bool
    visible: bool = False  # nothing shows on a profile unless the receiver says so
    sha256: str | None = Field(default=None, max_length=64)


class VisibleIn(BaseModel):
    visible: bool


class AssistCheckIn(BaseModel):
    text: str = Field(max_length=2000)


@router.post("")
def give(body: GiveIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    made = svc.give(db, p.user_id, body.receiver_id, body.text, body.context_kind, body.context_id, body.link)
    return views.one(db, db.get(Assist, made["id"]), p.user_id)


@router.get("/limits")
def limits(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return svc.limits(db, p.user_id)


@router.get("/received")
def received(limit: Limit = 50, offset: Offset = 0, p: Principal = Depends(get_principal),
             db: Session = Depends(get_db)) -> list[dict]:
    return views.box(db, p.user_id, "received", limit, offset)


@router.get("/given")
def given(limit: Limit = 50, offset: Offset = 0, p: Principal = Depends(get_principal),
          db: Session = Depends(get_db)) -> list[dict]:
    return views.box(db, p.user_id, "given", limit, offset)


@router.get("/me/export", dependencies=[Depends(exports_open)])
def export_me(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return svc.export_user_data(db, p.user_id)


@router.get("/user/{user_id}")
def profile_summary(user_id: str, limit: Limit = views.RECENT, offset: Offset = 0,
                    p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    # Missing, gone and blocked answer the same.
    if user_id != p.user_id and (db.get(User, user_id) is None or user_id not in safety.reachable(db, {user_id})
                                 or safety.is_blocked(db, p.user_id, user_id)):
        raise NotFound("user not found")
    return views.summary(db, user_id, p.user_id, limit, offset)


@router.patch("/{assist_id}")
def edit(assist_id: str, body: AssistEditIn, p: Principal = Depends(require_member_human),
         db: Session = Depends(get_db)) -> dict:
    return views.one(db, svc.edit(db, assist_id, p.user_id, body.text, body.context_kind, body.link), p.user_id)


@router.post("/{assist_id}/withdraw")
def withdraw(assist_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return views.one(db, svc.withdraw(db, assist_id, p.user_id), p.user_id)


@router.post("/{assist_id}/respond")
def respond(assist_id: str, body: RespondIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    svc.respond(db, assist_id, p.user_id, body.accept, body.visible, body.sha256)
    return views.one(db, db.get(Assist, assist_id), p.user_id)


@router.post("/{assist_id}/visibility")
def visibility(assist_id: str, body: VisibleIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    svc.set_visible(db, assist_id, p.user_id, body.visible)
    return views.one(db, db.get(Assist, assist_id), p.user_id)


@router.get("/{assist_id}/verify")
def verify(assist_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    row = svc.readable(db, assist_id, p.user_id)
    names = safety.cards(db, {row.giver_id, row.receiver_id}, p.user_id)
    return proof.verify(db, row) | {
        side + "_name": (names.get(getattr(row, side + "_id")) or {}).get("display_name") or views.FORMER
        for side in ("giver", "receiver")}


@router.post("/{assist_id}/check")
def check(assist_id: str, body: AssistCheckIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    """Is a pasted copy of the thank-you the same as the sealed one?"""
    return {"matches": proof.matches(svc.readable(db, assist_id, p.user_id), body.text)}
