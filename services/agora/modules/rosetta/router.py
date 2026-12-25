"""Blind Spot Report routes. The member only; AI agents cannot read, consent or generate (require_member_human)."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_member_human
from agora.core.db import get_db
from agora.core.errors import Forbidden, NotFound
from agora.fieldlimits import HASH

from . import search, service

router = APIRouter(prefix="/rosetta", tags=["rosetta"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(require_member_human)]


class FeedbackIn(BaseModel):
    item_key: str = Field(max_length=HASH)
    verdict: Literal["useful", "not_new", "wrong"]


class ConsentIn(BaseModel):
    search: bool


@router.get("/report")
def get_report(p: Me, db: DB) -> dict:
    """Own report and its state. Written on first read, or refreshed when stale, only for members who opted in to AI
    features AND agreed to the outside literature search; otherwise the answer says what is missing."""
    error = None
    if service.ai_opted_in(db, p.user_id) and service.search_consented(db, p.user_id) and search.available():
        row = service.get_row(db, p.user_id)
        first = row is None or (row.state == "new" and not row.runs)
        if first or (row.state != "new" and service.refresh_due(row)):
            try:
                service.generate(db, p.user_id, commit=db.commit)
            except HTTPException as exc:  # reading never fails because writing a new report did
                error = str(exc.detail)
    return service.state_dict(db, p.user_id, error)


@router.put("/consent")
def consent(body: ConsentIn, p: Me, db: DB) -> dict:
    """Agree (or withdraw agreement) to send research queries to the outside literature search."""
    service.set_search_consent(db, p.user_id, body.search)
    return service.state_dict(db, p.user_id)


@router.post("/report/regenerate")
def regenerate(p: Me, db: DB) -> dict:
    if not service.ai_opted_in(db, p.user_id):
        raise Forbidden(service.OPT_IN_NOTICE)
    if not service.search_consented(db, p.user_id):
        raise Forbidden("Agree to the literature search first. " + service.SEARCH_NOTICE)
    service.generate(db, p.user_id, commit=db.commit)
    return service.state_dict(db, p.user_id)


@router.delete("/report")
def delete_report(p: Me, db: DB) -> dict:
    service.delete_report(db, p.user_id)
    return service.state_dict(db, p.user_id)


@router.post("/feedback")
def feedback(body: FeedbackIn, p: Me, db: DB) -> dict:
    row = service.get_row(db, p.user_id)
    if row is None:
        raise NotFound("no report")
    try:
        service.add_feedback(db, p.user_id, row, body.item_key, body.verdict)
    except LookupError as exc:
        raise NotFound(str(exc)) from exc
    return {"ok": True}
