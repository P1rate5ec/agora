"""Routes under /v1/passport. The fixed paths come before `/{agent_id}`, which would otherwise swallow them."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human, require_human, require_member_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import CODE, ITEMS, TEXT, Text

from . import allowance, approvals, page, purposes, service, signing
from . import terms as standing_terms

router = APIRouter(prefix="/passport", tags=["passport"])

Limit = Query(50, ge=1, le=200)
Offset = Query(0, ge=0, le=100_000)


class AllowanceIn(BaseModel):
    per_tx_minor: int = Field(ge=0)
    per_day_minor: int = Field(ge=0)
    per_month_minor: int = Field(ge=0)
    purposes: list[Text] = Field([], max_length=ITEMS)
    counterparties: list[Text] | None = Field(None, max_length=ITEMS)
    currency: str = Field("CAD", max_length=CODE)
    enabled: bool = True


class TermsIn(BaseModel):
    offers: list[dict[str, Any]] = Field(max_length=ITEMS)


class PrefsIn(BaseModel):
    owner_display: str = Field(max_length=TEXT)


class VerifyIn(BaseModel):
    passport: dict[str, Any]


@router.get("/keys")
def keys() -> dict:
    return signing.public_key_info()


@router.post("/verify")
def verify(body: VerifyIn, db: Session = Depends(get_db)) -> dict:
    """Public. `valid` is true only for an unaltered, unexpired copy that its owner has not taken back."""
    return service.verify(db, body.passport)


# ---------------------------------------------------------------- the owner's agents

@router.get("/agents")
def my_agents(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return service.overview(db, p.user_id)


@router.get("/agents/{agent_id}/preview")
def preview(agent_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return service.preview(db, p.user_id, agent_id)


@router.post("/agents/{agent_id}/withdraw")
def withdraw(agent_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return service.withdraw(db, p.user_id, agent_id)


@router.post("/agents/{agent_id}/share")
def share(agent_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return service.share_again(db, p.user_id, agent_id)


@router.put("/agents/{agent_id}/prefs")
def put_prefs(agent_id: str, body: PrefsIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return {"owner_display": service.set_owner_display(db, p.user_id, agent_id, body.owner_display).owner_display}


@router.get("/agents/{agent_id}/groups")
def my_groups(agent_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> list[dict]:
    return service.owner_groups(db, p.user_id, agent_id)


# ---------------------------------------------------------------- allowance (18+: it lets an agent agree to payments)

@router.get("/spend-options")
def spend_options(p: Principal = Depends(require_human)) -> dict:
    return purposes.options()


@router.put("/agents/{agent_id}/allowance")
def put_allowance(agent_id: str, body: AllowanceIn, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    allowance.set_allowance(db, p.user_id, agent_id, **body.model_dump())
    return allowance.get_allowance(db, p.user_id, agent_id) or {}


@router.get("/agents/{agent_id}/allowance")
def get_allowance(agent_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    a = allowance.get_allowance(db, p.user_id, agent_id)
    if a is None:
        raise NotFound("no allowance set")
    return a


@router.get("/agents/{agent_id}/spends")
def spends(agent_id: str, limit: int = Limit, offset: int = Offset, p: Principal = Depends(require_human),
           db: Session = Depends(get_db)) -> list[dict]:
    return allowance.list_spends(db, p.user_id, agent_id, limit, offset)


@router.post("/agents/{agent_id}/spends/{spend_id}/release")
def release(agent_id: str, spend_id: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return allowance.release_by_owner(db, p.user_id, agent_id, spend_id)


@router.get("/approvals")
def list_approvals(waiting: bool = False, limit: int = Limit, offset: int = Offset, p: Principal = Depends(require_human),
                   db: Session = Depends(get_db)) -> list[dict]:
    return approvals.list_for_owner(db, p.user_id, waiting, limit, offset)


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return approvals.decide(db, p.user_id, approval_id, True)


@router.post("/approvals/{approval_id}/{decision}")
def refuse(approval_id: str, decision: Literal["reject", "take-back"], p: Principal = Depends(require_human),
           db: Session = Depends(get_db)) -> dict:
    """Saying no, or taking a yes back while the agent has not used it, is never age-gated."""
    if decision == "reject":
        return approvals.decide(db, p.user_id, approval_id, False)
    return approvals.take_back(db, p.user_id, approval_id)


# ---------------------------------------------------------------- standing terms

@router.get("/terms")
def my_terms(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> list[dict]:
    return standing_terms.mine(db, p.user_id)


@router.get("/terms/{kind}/{subject_id}")
def terms(kind: str, subject_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return standing_terms.get_for(db, p.user_id, kind, subject_id)


@router.put("/terms/{kind}/{subject_id}")
def put_terms(kind: str, subject_id: str, body: TermsIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return standing_terms.publish(db, p.user_id, kind, subject_id, body.offers)


@router.delete("/terms/{kind}/{subject_id}", status_code=204)
def delete_terms(kind: str, subject_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    standing_terms.withdraw(db, p.user_id, kind, subject_id)


# ---------------------------------------------------------------- public

@router.get("/{agent_id}", response_model=None)
def passport(agent_id: str, response: Response, format: str = "json", db: Session = Depends(get_db)) -> Any:
    """Public. JSON by default; `?format=html` renders a readable page."""
    doc = service.build_passport(db, agent_id)
    if format == "html":
        return page.render(doc)
    response.headers["Cache-Control"] = "no-store"  # a kept copy must be a deliberate one: it can be withdrawn
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return doc
