from __future__ import annotations

import os
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.core.groups import membership
from agora.core.ids import utcnow
from agora.fieldlimits import ID, TEXT

from . import owners, service, titles, votes
from .models import Acknowledgement, Rulebook
from .people import names

HISTORY_PAGE = 50


def _flag() -> None:
    if os.environ.get("AGORA_FLAG_RULEBOOKS", "0") != "1":
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(prefix="/rulebooks", tags=["rulebooks"], dependencies=[Depends(_flag)])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_human)]


class ProposeIn(BaseModel):
    template: str = Field(max_length=TEXT)
    params: dict = Field(default_factory=dict, max_length=10)


class PreviewIn(ProposeIn):
    subject_id: str | None = Field(None, max_length=ID)


class ObjectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=3900)


class OfficeNoteIn(BaseModel):
    office: str = Field(min_length=1, max_length=200)
    statement: str = Field(min_length=1, max_length=2000)
    acknowledged_on: date


def _member(db: Session, group_id: str, p: Principal) -> str:
    """The caller's role; 404 for anyone else, so a group's existence does not show."""
    m = membership(db, group_id, p.user_id)
    if m is None:
        raise NotFound("group not found")
    return m.role


def _invalid(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


def _named(db: Session, viewer_id: str, result: dict) -> dict:
    """Adds display names to the people in a set of default owners."""
    ids = [o.get("user_id") for o in result["owners"]] + result["contributor_ids"]
    who = names(db, viewer_id, ids)
    return {**result,
            "owners": [{**o, "name": who[o["user_id"]]} if o.get("user_id") else o for o in result["owners"]],
            "contributors": [{"user_id": u, "name": who[u]} for u in result["contributor_ids"]]}


@router.get("/templates")
def templates(p: Me) -> dict:
    return {"templates": service.TEMPLATES, "exit_rules": service.EXIT_RULES, "kinds": service.KINDS,
            "statement": service.STATEMENT}


@router.get("/groups/{group_id}")
def group_rulebooks(group_id: str, p: Me, db: DB, offset: int = Query(0, ge=0)) -> dict:
    """The rulebook in force, the open proposal, and a page of history (newest versions first page, listed oldest
    first within the page)."""
    from agora.modules.governance import api as gov_api

    role = _member(db, group_id, p)
    gov_api.close_due_votes(db)
    where = Rulebook.group_id == group_id
    total = db.scalar(select(func.count()).select_from(Rulebook).where(where)) or 0
    rows = db.scalars(select(Rulebook).where(where).order_by(Rulebook.version.desc())
                      .offset(offset).limit(HISTORY_PAGE)).all()[::-1]
    act, pending = service.active(db, group_id), service.with_status(db, group_id, "proposed")
    shown = [r.id for r in [*rows, act, pending] if r]
    acks = db.scalars(select(Acknowledgement).where(Acknowledgement.rulebook_id.in_(shown))
                      .order_by(Acknowledgement.created_at)).all() if shown else []
    who = names(db, p.user_id, [r.proposed_by for r in [*rows, act, pending] if r] + [a.added_by for a in acks])

    def view(r: Rulebook) -> dict[str, Any]:
        return {**service.to_dict(r), "proposed_by_name": who.get(r.proposed_by, ""),
                "can_withdraw": r.status == "proposed" and (role == "admin" or r.proposed_by == p.user_id),
                "acknowledgements": [{**votes.ack_dict(a), "added_by_name": who.get(a.added_by, "")}
                                     for a in acks if a.rulebook_id == r.id]}

    return {"active": view(act) if act else None, "pending": view(pending) if pending else None,
            "history": [view(r) for r in rows], "total": total, "page_size": HISTORY_PAGE, "my_role": role,
            "statement": service.STATEMENT}


@router.post("/groups/{group_id}/propose")
def propose(group_id: str, body: ProposeIn, p: Human, db: DB) -> dict:
    """Adoption and amendment both go through a group vote (governance)."""
    _member(db, group_id, p)
    try:
        rb = votes.propose(db, group_id, p.user_id, body.template, body.params)
    except ValueError as exc:
        raise _invalid(exc) from exc
    return service.to_dict(rb)


@router.post("/groups/{group_id}/rulebooks/{rulebook_id}/withdraw")
def withdraw_proposal(group_id: str, rulebook_id: str, p: Human, db: DB) -> dict:
    _member(db, group_id, p)
    return service.to_dict(votes.withdraw(db, group_id, rulebook_id, p.user_id))


@router.get("/groups/{group_id}/preview")
def preview(group_id: str, p: Me, db: DB, subject_id: str | None = Query(None, max_length=ID)) -> dict:
    _member(db, group_id, p)
    d = owners.default_owners(db, group_id, subject_id)
    if d is None:
        raise NotFound("this group has no active rulebook")
    return _named(db, p.user_id, d)


@router.post("/groups/{group_id}/preview")
def preview_change(group_id: str, body: PreviewIn, p: Me, db: DB) -> dict:
    """What would change: shares now and under these settings. Saves nothing."""
    _member(db, group_id, p)
    try:
        params = service.validate(body.template, body.params)
    except ValueError as exc:
        raise _invalid(exc) from exc
    draft = Rulebook(id="", group_id=group_id, template=body.template, params=params, version=0)
    after = owners.compute(db, draft, group_id, body.subject_id)
    now = owners.default_owners(db, group_id, body.subject_id)
    return {"current": _named(db, p.user_id, now) if now else None,
            "proposed": _named(db, p.user_id, after) if after else None, "statement": service.STATEMENT}


@router.post("/groups/{group_id}/rulebooks/{rulebook_id}/acknowledgements", status_code=201)
def add_ack(group_id: str, rulebook_id: str, body: OfficeNoteIn, p: Human, db: DB) -> dict:
    _member(db, group_id, p)
    return votes.ack_dict(votes.add_acknowledgement(db, group_id, rulebook_id, p.user_id, body.office,
                                                    body.statement, body.acknowledged_on))


@router.delete("/groups/{group_id}/acknowledgements/{ack_id}")
def delete_ack(group_id: str, ack_id: str, p: Human, db: DB) -> dict:
    _member(db, group_id, p)
    votes.delete_acknowledgement(db, group_id, ack_id, p.user_id)
    return {"ok": True}


@router.get("/groups/{group_id}/titles")
def group_titles(group_id: str, p: Me, db: DB, offset: int = Query(0, ge=0)) -> dict:
    _member(db, group_id, p)
    return titles.listing(db, group_id, p.user_id, offset)


@router.post("/titles/{title_id}/object")
def object_to_defaults(title_id: str, body: ObjectIn, p: Human, db: DB) -> dict:
    """Any group member may object to rulebook-computed defaults within the window; this disputes the title."""
    try:
        return titles.object_to(db, title_id, p.user_id, body.reason, utcnow())
    except ValueError as exc:
        raise _invalid(exc) from exc


@router.delete("/titles/{title_id}/object")
def withdraw_objection(title_id: str, p: Human, db: DB) -> dict:
    titles.withdraw(db, title_id, p.user_id)
    return {"ok": True}
