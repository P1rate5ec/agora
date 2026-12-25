from __future__ import annotations

import os
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_admin
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import BLOB, Name
from agora.modules.account.api import MemberHuman

from . import api, loans, service
from .models import GrantApplication, GrantLoan


def _flag() -> None:
    """Ships OFF until funder-confidentiality legal review (docs/NEEDS_HUMAN.md)."""
    if os.environ.get("AGORA_FLAG_GRANTSHELF", "0") != "1":
        raise NotFound("feature not enabled")


router = APIRouter(prefix="/grantshelf", tags=["grantshelf"], dependencies=[Depends(_flag)])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Part = Literal["full_text", "aims_page", "reviewer_summary"]
ShowLender = Literal["anonymous", "pen_name"]
DOCS_PATH = "/v1/grantshelf/applications/{app_id}/docs/full_text"


class Audience(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["everyone", "connections", "field", "career_stage"] = "everyone"
    fields: list[Name] = Field(default_factory=list, max_length=20)
    career_stages: list[Name] = Field(default_factory=list, max_length=20)


class AppIn(BaseModel):
    funder: Label
    scheme: Label
    year: int = Field(ge=1990, le=2100)
    field: Label
    outcome: Literal["funded", "not_funded"]
    score_band: str | None = Field(default=None, max_length=100)
    audience: Audience | None = None
    show_lender: ShowLender = "anonymous"


class AppPatch(BaseModel):
    audience: Audience | None = None
    show_lender: ShowLender | None = None
    score_band: str | None = Field(default=None, max_length=100)


class DocIn(BaseModel):
    ciphertext: str = Field(max_length=BLOB)
    nonce: str = Field(max_length=32)
    owner_wrapped_key: dict[str, Any]
    sha256: str = Field(min_length=64, max_length=64)  # the salted commitment, never a plain hash of the text
    commit_alg: Literal["hmac-sha256-salted/v2"] = "hmac-sha256-salted/v2"
    encrypted_meta: dict[str, Any]
    redaction_confirmed: bool = False


class RequestIn(BaseModel):
    part: Part
    message: str = Field(default="", max_length=1000)


class ApproveIn(BaseModel):
    wrapped_key: dict[str, Any]
    expires_in_hours: int = Field(default=72, ge=1, le=24 * loans.MAX_LOAN_DAYS)
    recipient_fingerprint: str | None = Field(default=None, max_length=64)  # fingerprint of the key wrapped to
    acknowledge_key_change: bool = False  # needed for 72 hours after the borrower replaced their key
    doc_sha256: str | None = Field(default=None, max_length=64)  # the version of the part whose key was wrapped


class ThanksIn(BaseModel):
    text: str = Field(default="Thank you for lending your application.", min_length=1, max_length=500)


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


def _own_app(db: Session, app_id: str, p: Principal) -> GrantApplication:
    a = service.lock_application(db, app_id)
    if a is None or a.lender_id != p.user_id or a.status != "active":
        raise NotFound("application not found")
    return a


def _loan_for(db: Session, loan_id: str, p: Principal, role: str) -> GrantLoan:
    loan = loans.locked(db, loan_id)
    who = loan.lender_id if loan and role == "lender" else (loan.borrower_id if loan else None)
    if loan is None or who != p.user_id:
        raise NotFound("loan not found")
    return loan


@router.get("/redaction-checklist")
def checklist(_: Me) -> dict:
    return {"checklist": service.REDACTION_CHECKLIST, "terms": service.TERMS, "notice": service.NOTICE,
            "max_content_bytes": service.vault().max_content_bytes("PUT", DOCS_PATH.format(app_id="x"), BLOB)}


@router.get("/stats")
def usage(_: Annotated[Principal, Depends(require_admin)], db: DB, days: Annotated[int, Query(ge=1, le=365)] = 30) -> dict:
    """Counts only (staff)."""
    return api.outcomes(db, days)


@router.post("/applications", status_code=201)
def add_application(body: AppIn, p: MemberHuman, db: DB) -> dict:
    try:
        a = service.create_application(db, p.user_id, body.model_dump())
    except ValueError as exc:
        raise _bad(exc) from exc
    return service.app_meta(db, a, own=True)


@router.get("/applications/mine")
def my_applications(p: Me, db: DB) -> list[dict]:
    rows = db.execute(select(GrantApplication).where(GrantApplication.lender_id == p.user_id,
                                                      GrantApplication.status == "active")
                      .order_by(GrantApplication.created_at.desc())).scalars().all()
    offers = service.parts_for(db, [a.id for a in rows])
    return [service.app_meta(db, a, own=True, offers=offers.get(a.id, [])) for a in rows]


@router.patch("/applications/{app_id}")
def change_application(app_id: str, body: AppPatch, p: MemberHuman, db: DB) -> dict:
    """Who may find it, whether my pen name shows, and the score band."""
    a = _own_app(db, app_id, p)
    try:
        service.update_application(db, a, body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise _bad(exc) from exc
    return service.app_meta(db, a, own=True)


@router.put("/applications/{app_id}/docs/{part}")
def upload_doc(app_id: str, part: str, body: DocIn, p: MemberHuman, db: DB) -> dict:
    a = _own_app(db, app_id, p)
    try:
        doc = service.put_doc(db, a, part, body.model_dump())
    except ValueError as exc:
        raise _bad(exc) from exc
    return {"application_id": a.id, "part": part, "sha256": doc.sha256, "seal_id": doc.seal_id}


@router.get("/applications/{app_id}/docs/{part}")
def own_doc(app_id: str, part: str, p: Me, db: DB, content: bool = True) -> dict:
    """My own encrypted part. `content=false` leaves the ciphertext out (enough to wrap its key for a borrower)."""
    a = _own_app(db, app_id, p)
    doc = service.get_doc(db, a.id, part, content=content)
    if doc is None:
        raise NotFound("document not found")
    d = {"part": part, "nonce": doc.nonce, "owner_wrapped_key": doc.owner_wrapped_key, "sha256": doc.sha256,
         "commit_alg": doc.commit_alg, "encrypted_meta": doc.encrypted_meta}
    return {**d, "ciphertext": doc.ciphertext} if content else d


@router.delete("/applications/{app_id}/docs/{part}")
def remove_doc(app_id: str, part: str, p: MemberHuman, db: DB) -> dict:
    service.remove_doc(db, _own_app(db, app_id, p), part)
    return {"ok": True}


@router.delete("/applications/{app_id}")
def withdraw(app_id: str, p: MemberHuman, db: DB) -> dict:
    service.withdraw(db, _own_app(db, app_id, p))
    return {"ok": True}


@router.get("/search")
def search(p: Me, db: DB, funder: Annotated[str, Query(max_length=200)] = "", scheme: Annotated[str, Query(max_length=200)] = "",
           field: Annotated[str, Query(max_length=200)] = "", year: Annotated[int | None, Query(ge=1900, le=2100)] = None) -> list[dict]:
    return service.search(db, p.user_id, funder, scheme, field, year)  # metadata only, never content


@router.post("/applications/{app_id}/loans", status_code=201)
def request_loan(app_id: str, body: RequestIn, p: MemberHuman, db: DB) -> dict:
    return loans.loan_dict(db, loans.request_loan(db, app_id, p.user_id, body.part, body.message.strip()), p.user_id)


@router.get("/loans/incoming")
def incoming(p: Me, db: DB) -> list[dict]:
    return loans.listing(db, p.user_id, "lender")


@router.get("/loans/mine")
def mine(p: Me, db: DB) -> list[dict]:
    return loans.listing(db, p.user_id, "borrower")


@router.get("/loans/{loan_id}/borrower-key")
def borrower_key(loan_id: str, p: MemberHuman, db: DB) -> dict:
    return loans.borrower_key(db, _loan_for(db, loan_id, p, "lender"))


@router.post("/loans/{loan_id}/approve")
def approve(loan_id: str, body: ApproveIn, p: MemberHuman, db: DB) -> dict:
    first = db.get(GrantLoan, loan_id)
    if first is None or first.lender_id != p.user_id:
        raise NotFound("loan not found")
    service.lock_application(db, first.application_id)  # before the loan, the order uploads and withdrawals use
    loan = _loan_for(db, loan_id, p, "lender")
    try:
        loans.approve(db, loan, body.wrapped_key, body.expires_in_hours, body.recipient_fingerprint,
                      body.acknowledge_key_change, body.doc_sha256)
    except ValueError as exc:
        raise _bad(exc) from exc
    return loans.loan_dict(db, loan, p.user_id)


@router.post("/loans/{loan_id}/decline")
def decline(loan_id: str, p: MemberHuman, db: DB) -> dict:
    loan = _loan_for(db, loan_id, p, "lender")
    loans.decline(db, loan)
    return loans.loan_dict(db, loan, p.user_id)


@router.post("/loans/{loan_id}/revoke")
def revoke(loan_id: str, p: MemberHuman, db: DB) -> dict:
    loan = _loan_for(db, loan_id, p, "lender")
    loans.revoke(db, loan)
    return loans.loan_dict(db, loan, p.user_id)


@router.post("/loans/{loan_id}/return")
def give_back(loan_id: str, p: MemberHuman, db: DB) -> dict:
    """The borrower takes back a waiting request, or returns a loan early."""
    loan = _loan_for(db, loan_id, p, "borrower")
    loans.give_back(db, loan)
    return loans.loan_dict(db, loan, p.user_id)


@router.post("/loans/{loan_id}/accept-terms")
def accept_terms(loan_id: str, p: MemberHuman, db: DB) -> dict:
    loan = _loan_for(db, loan_id, p, "borrower")
    loans.accept_terms(db, loan)
    return loans.loan_dict(db, loan, p.user_id)


@router.get("/loans/{loan_id}/content", response_model=None)
def content(loan_id: str, p: MemberHuman, db: DB) -> dict | JSONResponse:
    loan = _loan_for(db, loan_id, p, "borrower")
    try:
        return loans.open_loan(db, loan)
    except PermissionError as exc:  # returned, not raised, so that the refusal in the access log is kept
        return JSONResponse(status_code=410, content={"detail": str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=403, content={"detail": str(exc)})
    except LookupError as exc:
        raise NotFound(str(exc)) from exc


@router.get("/loans/{loan_id}/access-log")
def access_log(loan_id: str, p: Me, db: DB) -> list[dict]:
    return loans.access_log(db, _loan_for(db, loan_id, p, "lender"))


@router.post("/loans/{loan_id}/thanks")
def thanks(loan_id: str, body: ThanksIn, p: MemberHuman, db: DB) -> dict:
    loan = _loan_for(db, loan_id, p, "borrower")
    loans.thank(db, loan, body.text)
    return {"sent": True}
