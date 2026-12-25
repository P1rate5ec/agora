"""The Folklore File routes. Behind AGORA_FLAG_FOLKLORE (off by default: needs legal review)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE
from agora.modules.staffaudit import api as staffaudit

from . import insiders, service


def _flag() -> None:
    if not service.flag_enabled():
        raise HTTPException(status_code=404, detail="feature not enabled")


def _member(p: Principal = Depends(require_member_human)) -> Principal:
    """The age gate first, then the flag, so the gate holds on every member route whether the flag is on or off."""
    _flag()
    return p


router = APIRouter(prefix="/folklore", tags=["folklore"])
_STAFF = [Depends(_flag)]


class StatementIn(BaseModel):
    scope_kind: str = Field(max_length=CODE)
    scope_name: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=1000)


class VoteIn(BaseModel):
    vote: str = Field(max_length=CODE)


class ReportIn(BaseModel):
    reason: str = Field(default="report", max_length=200)


class ModerateIn(BaseModel):
    action: str = Field(max_length=CODE)


@router.post("/statements", status_code=201)
def submit(body: StatementIn, p: Principal = Depends(_member), db: Session = Depends(get_db)):
    st = service.submit(db, p.user_id, body.scope_kind, body.scope_name, body.text)
    return {"id": st.id, "status": st.status}


@router.get("/scopes")
def scopes(p: Principal = Depends(_member), db: Session = Depends(get_db)) -> dict:
    """What the member can write about (their verified topics, fields and badges), and the rules of the bar."""
    return {"scopes": insiders.suggested_scopes(db, p.user_id), "kinds": list(service.SCOPE_KINDS),
            "min_confirmations": service.min_confirmations()}


@router.get("/statements/mine")
def mine(p: Principal = Depends(_member), db: Session = Depends(get_db)):
    return service.mine(db, p.user_id)


@router.post("/statements/{statement_id}/withdraw")
def withdraw(statement_id: str, p: Principal = Depends(_member), db: Session = Depends(get_db)):
    service.withdraw(db, p.user_id, statement_id)
    return {"status": "withdrawn"}


@router.get("/reviews")
def reviews(p: Principal = Depends(_member), db: Session = Depends(get_db)):
    return service.pending_reviews(db, p.user_id)


@router.post("/reviews/{review_id}")
def vote(review_id: str, body: VoteIn, p: Principal = Depends(_member), db: Session = Depends(get_db)):
    service.vote(db, p.user_id, review_id, body.vote)
    return {"recorded": True}


@router.get("/entries")
def entries(scope_kind: str = Query("", max_length=CODE), scope_name: str = Query("", max_length=200),
            q: str = Query("", max_length=200), offset: int = Query(0, ge=0, le=10_000),
            p: Principal = Depends(_member), db: Session = Depends(get_db)):
    return service.entries(db, scope_kind, scope_name, q, offset, viewer_id=p.user_id)


@router.post("/entries/{statement_id}/report")
def report(statement_id: str, body: ReportIn, p: Principal = Depends(_member), db: Session = Depends(get_db)):
    return service.report(db, p.user_id, statement_id, body.reason)


@router.get("/admin/statements", dependencies=_STAFF)
def staff_statements(status: Literal["hidden", "taken_down"] = "hidden", p: Principal = Depends(staffaudit.staff_human),
                     db: Session = Depends(get_db)):
    """Entries that reports hid (or staff took down). Never who wrote or reported them."""
    staffaudit.record(db, p, "folklore.statements_view", (), ("folklore_statements", status))
    return service.staff_statements(db, status)


@router.post("/admin/statements/{statement_id}", dependencies=_STAFF)
def moderate(statement_id: str, body: ModerateIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)):
    return staffaudit.audited(db, p, "folklore.moderate", service.moderate(db, statement_id, body.action),
                              ("folklore_statement", statement_id))


@router.post("/admin/maintenance", dependencies=_STAFF)
def maintenance(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)):
    staffaudit.record(db, p, "folklore.maintenance", (), ("folklore", None))
    return service.run_maintenance(db)
