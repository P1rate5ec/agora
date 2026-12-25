"""Ledger routes. Members only; AI agents cannot sign, log or review on their own."""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.auth import Principal, get_principal, require_adult_human, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, HASH, ID, ITEMS, LINE, NAME, ROWS, TEXT, URL, Text
from agora.modules.tripwire.api import exports_open

from . import agreement_text, credit, creditexport
from . import agreements as ag
from . import contributions as co
from .people import names

router = APIRouter(prefix="/ledger", tags=["ledger"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_member_human)]
Adult = Annotated[Principal, Depends(require_adult_human)]  # agreements between people: adults only
Subject = Annotated[str | None, Query(max_length=ID)]


class AgreementIn(BaseModel):
    group_id: str = Field(max_length=ID)
    title: str = Field("Collaboration agreement", max_length=NAME)
    sections: dict[str, Text] | None = Field(None, max_length=40)
    authorship_order: list[Text] | None = Field(None, max_length=ROWS)


class DraftIn(BaseModel):
    title: str | None = Field(None, max_length=NAME)
    sections: dict[str, Text] | None = Field(None, max_length=40)
    authorship_order: list[Text] | None = Field(None, max_length=ROWS)
    change_note: str | None = Field(None, max_length=LINE)
    base_sha256: str | None = Field(None, max_length=HASH)


class AmendIn(BaseModel):
    change_note: str = Field("", max_length=LINE)


class ReasonIn(BaseModel):
    reason: str = Field("", max_length=LINE)


class SignIn(BaseModel):
    version: int | None = Field(None, ge=1, le=100_000)
    # Fingerprint of the text the signer read (version.content_sha256); none, or another, is refused.
    content_sha256: str | None = Field(None, max_length=HASH)


class ContributionIn(BaseModel):
    group_id: str = Field(max_length=ID)
    subject_id: str = Field(max_length=ID)
    kind: str = Field(max_length=CODE)
    description: str = Field(default="", max_length=4000)
    links: list[Annotated[str, Field(max_length=URL)]] = Field([], max_length=ROWS)
    hashes: list[Text] = Field([], max_length=ROWS)
    date: dt.date | None = None
    corrects_id: str | None = Field(None, max_length=ID)
    credit_roles: list[Text] = Field([], max_length=ITEMS)


class ReviewIn(BaseModel):
    verdict: str = Field(max_length=TEXT)
    note: str = Field("", max_length=LINE)


class NoteIn(BaseModel):
    note: str = Field("", max_length=LINE)


class MappingIn(BaseModel):
    roles: list[Text] = Field(max_length=ITEMS)


def _show(db: Session, agreement_id: str, p: Principal) -> dict[str, Any]:
    return ag.agreement_dict(db, ag.readable(db, agreement_id, p.user_id)[0], viewer_id=p.user_id)


# ---- agreements -----------------------------------------------------------------------------------------------------
@router.get("/agreements/template")
def get_template(_: Me) -> dict[str, Any]:
    return ag.template()


@router.post("/agreements", status_code=201)
def create_agreement(body: AgreementIn, p: Human, db: DB) -> dict[str, Any]:
    return _show(db, ag.create_agreement(db, body.group_id, p.user_id, body.title, body.sections, body.authorship_order).id, p)


@router.get("/agreements/signed")
def my_agreements(p: Me, db: DB) -> list[dict[str, Any]]:
    """Agreements I signed, also in groups I have left."""
    return [ag.agreement_dict(db, a, viewer_id=p.user_id) for a in ag.signed_by(db, p.user_id)]


@router.get("/groups/{group_id}/agreements")
def list_agreements(group_id: str, p: Me, db: DB) -> list[dict[str, Any]]:
    groups.require_member(db, group_id, p.user_id)
    return [ag.agreement_dict(db, a, viewer_id=p.user_id) for a in ag.agreements_for_group(db, group_id)]


@router.get("/agreements/{agreement_id}")
def get_agreement(agreement_id: str, p: Me, db: DB) -> dict[str, Any]:
    return _show(db, agreement_id, p)


@router.patch("/agreements/{agreement_id}")
def edit(agreement_id: str, body: DraftIn, p: Human, db: DB) -> dict[str, Any]:
    ag.edit_draft(db, agreement_id, p.user_id, body.sections, body.authorship_order, body.change_note, body.title, body.base_sha256)
    return _show(db, agreement_id, p)


@router.get("/agreements/{agreement_id}/diff")
def compare(agreement_id: str, p: Me, db: DB, old: Annotated[int, Query(ge=1)], new: Annotated[int, Query(ge=1)]) -> dict[str, Any]:
    a, versions = ag.readable(db, agreement_id, p.user_id)
    by_number = {v.version: v for v in versions}
    if old not in by_number or new not in by_number:
        raise ag.BadRequest("this agreement has no such version")
    out = agreement_text.diff(by_number[old], by_number[new])
    ids = {*out["authorship_order"]["from"], *out["authorship_order"]["to"], *out["parties"]["joined"], *out["parties"]["left"]}
    return {**out, "agreement_id": a.id, "people": names(db, ids)}


@router.get("/agreements/{agreement_id}/versions/{version}/document", dependencies=[Depends(exports_open)])
def document(agreement_id: str, version: int, p: Me, db: DB) -> dict[str, Any]:
    """A copy to keep: readable text, plus the exact sealed record (its SHA-256 is the version's `sha256`)."""
    a, versions = ag.readable(db, agreement_id, p.user_id)
    v = next((x for x in versions if x.version == version), None)
    if v is None:
        raise ag.BadRequest("this agreement has no such version")
    sigs = ag.signatures(db, v.id)
    people = names(db, {*v.parties, *v.authorship_order})
    return {"filename": f"agreement-v{v.version}.txt", "media_type": "text/plain",
            "content": agreement_text.as_text(a, v, sigs, people), "sealed_text": v.sealed_text, "sha256": v.sha256,
            "seal_id": v.seal_id}


@router.post("/agreements/{agreement_id}/amend")
def amend(agreement_id: str, body: AmendIn, p: Human, db: DB) -> dict[str, Any]:
    ag.amend(db, agreement_id, p.user_id, body.change_note)
    return _show(db, agreement_id, p)


@router.post("/agreements/{agreement_id}/propose")
def propose(agreement_id: str, p: Adult, db: DB) -> dict[str, Any]:
    ag.propose(db, agreement_id, p.user_id)
    return _show(db, agreement_id, p)


@router.post("/agreements/{agreement_id}/withdraw")
def withdraw(agreement_id: str, p: Human, db: DB, body: ReasonIn | None = None) -> dict[str, Any]:
    """Ask for changes: back to draft, signatures on this version are discarded."""
    ag.withdraw(db, agreement_id, p.user_id, body.reason if body else "")
    return _show(db, agreement_id, p)


@router.post("/agreements/{agreement_id}/sign")
def sign(agreement_id: str, body: SignIn, p: Adult, db: DB) -> dict[str, Any]:
    res = ag.sign(db, agreement_id, p.user_id, body.version, body.content_sha256)
    return {**res, "agreement": _show(db, agreement_id, p)}


@router.post("/agreements/{agreement_id}/end")
def end(agreement_id: str, p: Human, db: DB, body: ReasonIn | None = None) -> dict[str, Any]:
    ag.end(db, agreement_id, p.user_id, body.reason if body else "")
    return _show(db, agreement_id, p)


# ---- contributions --------------------------------------------------------------------------------------------------
def _one(db: Session, group_id: str, subject_id: str, contribution_id: str, p: Principal) -> dict[str, Any]:
    return next(e for e in co.entries(db, group_id, subject_id, viewer_id=p.user_id) if e["id"] == contribution_id)


@router.post("/contributions", status_code=201)
def log(body: ContributionIn, p: Human, db: DB) -> dict[str, Any]:
    c = co.log_contribution(db, body.group_id, body.subject_id, p.user_id, body.kind, body.description,
                            co.check_links(body.links), body.hashes, body.date, body.corrects_id, body.credit_roles)
    return _one(db, c.group_id, c.subject_id, c.id, p)


@router.get("/groups/{group_id}/contributions")
def list_contributions(group_id: str, p: Me, db: DB, subject_id: Subject = None, user_id: Subject = None,
                       order: Literal["oldest", "newest"] = "oldest", limit: int = Query(1000, ge=1, le=1000),
                       offset: int = Query(0, ge=0, le=1_000_000)) -> list[dict[str, Any]]:
    groups.require_member(db, group_id, p.user_id)
    rows = co.entries(db, group_id, subject_id, user_id, viewer_id=p.user_id)
    return (rows[::-1] if order == "newest" else rows)[offset:offset + limit]


@router.get("/groups/{group_id}/subjects")
def list_subjects(group_id: str, p: Me, db: DB) -> list[dict[str, Any]]:
    """Projects and papers with logged work (to pick from; nobody types an id)."""
    groups.require_member(db, group_id, p.user_id)
    return co.subjects(db, group_id, p.user_id)


@router.get("/groups/{group_id}/summary")
def get_summary(group_id: str, p: Me, db: DB, subject_id: Subject = None) -> dict[str, Any]:
    groups.require_member(db, group_id, p.user_id)
    return co.summary(db, group_id, subject_id)


@router.post("/contributions/{contribution_id}/review", status_code=201)
def review(contribution_id: str, body: ReviewIn, p: Human, db: DB) -> dict[str, Any]:
    r = co.review(db, contribution_id, p.user_id, body.verdict, body.note)
    return {"contribution_id": r.contribution_id, "verdict": r.verdict}


@router.post("/contributions/{contribution_id}/retract")
def retract(contribution_id: str, body: NoteIn, p: Human, db: DB) -> dict[str, Any]:
    """The author takes an entry back; it stays visible as taken back."""
    co.retract(db, contribution_id, p.user_id, body.note)
    return {"contribution_id": contribution_id, "retracted": True}


# ---- CRediT ---------------------------------------------------------------------------------------------------------
@router.get("/groups/{group_id}/credit-export", dependencies=[Depends(exports_open)])
def credit_file(group_id: str, p: Me, db: DB, subject_id: Annotated[str, Query(min_length=1, max_length=ID)],
                format: Literal["text", "json", "jats"] = "text") -> dict[str, str]:
    groups.require_member(db, group_id, p.user_id)
    return creditexport.export(credit.credit_statement(db, group_id, subject_id), format)


@router.get("/groups/{group_id}/credit")
def credit_for(group_id: str, p: Me, db: DB, subject_id: Annotated[str, Query(min_length=1, max_length=ID)]) -> dict[str, Any]:
    groups.require_member(db, group_id, p.user_id)
    return credit.credit_statement(db, group_id, subject_id)


@router.get("/groups/{group_id}/credit/{subject_id:path}")
def credit_export(group_id: str, subject_id: str, p: Me, db: DB) -> dict[str, Any]:
    groups.require_member(db, group_id, p.user_id)
    return credit.credit_statement(db, group_id, subject_id)


@router.get("/groups/{group_id}/credit-mapping")
def get_mapping(group_id: str, p: Me, db: DB) -> dict[str, Any]:
    m = groups.require_member(db, group_id, p.user_id)
    return {"roles": credit.CREDIT_ROLES, "mapping": credit.mapping_for(db, group_id), "can_edit": m.role == "admin" and not p.is_agent}


@router.put("/groups/{group_id}/credit-mapping/{kind}")
def put_mapping(group_id: str, kind: str, body: MappingIn, p: Human, db: DB) -> dict[str, Any]:
    groups.require_group_admin(db, group_id, p.user_id)
    return {"mapping": credit.set_mapping(db, group_id, kind, body.roles)}
