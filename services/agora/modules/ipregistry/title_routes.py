"""Routes for Titles, Terms and the Trail (included by router.py under /ipregistry). Flag: AGORA_FLAG_IP_TITLES."""
from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_member_human
from agora.core.db import get_db
from agora.core.errors import Forbidden, NotFound
from agora.core.groups import is_member
from agora.fieldlimits import CODE, HASH, ID, ITEMS, TEXT, Id, Name
from agora.modules.tripwire.api import exports_open

from . import changes, licensing, optional, people, titlepage, views
from . import terms as T
from . import titles as TT
from . import trail as TR
from .models import IPTitle
from .service import HEX64, disclosure_check


def titles_enabled() -> bool:
    return os.environ.get("AGORA_FLAG_IP_TITLES", "0") == "1"


def _flag() -> None:
    if not titles_enabled():
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(dependencies=[Depends(_flag)])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_member_human)]


class OwnerIn(BaseModel):
    user_id: str | None = Field(None, max_length=ID)
    name: str = Field(default="", max_length=200)
    share_bps: int = Field(ge=0, le=10_000)
    basis: str = Field(default="", max_length=300)


class TitleIn(BaseModel):
    item_kind: str = Field(max_length=CODE)
    title: str = Field(min_length=1, max_length=300)
    sha256: str = Field(min_length=64, max_length=64)
    owners: list[OwnerIn] | None = Field(None, max_length=ITEMS)
    group_id: str | None = Field(None, max_length=ID)
    contributor_ids: list[Id] = Field(default_factory=list, max_length=200)
    ownership_basis: str = Field(default="", max_length=2000)
    ledger_subject_id: str | None = Field(None, max_length=ID)
    vault_entry_ids: list[Id] = Field(default_factory=list, max_length=200)
    visibility: str | None = Field(None, max_length=CODE)  # default: the group when there is one, else private
    patent_safe: bool = False
    acknowledge_disclosure: bool | None = None


class TitlePatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    visibility: str | None = Field(None, max_length=CODE)
    patent_safe: bool | None = None
    acknowledge_disclosure: bool | None = None


class VersionIn(BaseModel):
    sha256: str = Field(min_length=64, max_length=64)
    note: str = Field("", max_length=1000)


class EdgeIn(BaseModel):
    parent_title_id: str | None = Field(None, max_length=ID)
    external: dict | None = None
    licence: str | None = Field(None, max_length=CODE)
    evidence: list[Name] = Field(default_factory=list, max_length=50)
    consent_ref: str | None = Field(default=None, max_length=300)


class TermsIn(BaseModel):
    licence_key: str = Field(max_length=HASH)
    field_of_use: str | None = Field(default=None, max_length=300)
    expires_on: str | None = Field(None, max_length=TEXT)
    custom_text: str | None = Field(default=None, max_length=50000)
    declared: dict | None = None
    acknowledge_disclosure: bool | None = None  # needed for own words on a public title


class DisputeIn(BaseModel):
    statement: str = Field(min_length=1, max_length=4000)


def _viewable(db: Session, title_id: str, p: Principal) -> IPTitle:
    t = db.get(IPTitle, title_id)
    if t is None or not TT.can_view(db, t, p.user_id):
        raise NotFound("title not found")
    return t


def _owned(db: Session, title_id: str, p: Principal) -> IPTitle:
    t = _viewable(db, title_id, p)
    if not TT.is_owner(t, p.user_id):
        raise Forbidden("only the title's owners can do this")
    return t


def _bad(exc: Exception) -> HTTPException:
    return Forbidden(str(exc)) if isinstance(exc, PermissionError) else HTTPException(status_code=422, detail=str(exc))


def _show(db: Session, title_id: str, p: Principal) -> dict:
    return views.title_dict(db, _viewable(db, title_id, p), p.user_id)


def _check_named(db: Session, p: Principal, ids: set[str], t: IPTitle | None = None) -> None:
    new = ids - {p.user_id} - (TT.required_cosigners(t) if t else set())
    people.check_humans(db, new)
    if any(not optional.may_name(db, p.user_id, i) for i in new):
        raise ValueError("someone you listed cannot be added; use their name only")


@router.get("/licences")
def licences(p: Me) -> dict:
    return {"licences": T.LICENCE_CATALOGUE, "note": "Plain summaries, not legal advice. Agora does not say which "
                                                     "licence you should choose."}


# ---- lists (before /titles/{id}) ------------------------------------------------------------------------------------
def _list(db: Session, rows: list[IPTitle], p: Principal) -> dict:
    return {"titles": [views.title_dict(db, t, p.user_id) for t in rows], "statement": TT.TITLE_STATEMENT}


@router.get("/titles")
def my_titles(p: Me, db: DB) -> dict:
    """Titles I made or am listed on; `my_answer_needed` marks those waiting for me."""
    ids = people.items_of(db, p.user_id, "title")
    rows = db.execute(select(IPTitle).where(IPTitle.id.in_(ids)).order_by(IPTitle.created_at.desc())).scalars().all()
    return _list(db, list(rows), p)


@router.get("/titles/public")
def public_titles(p: Me, db: DB, q: Annotated[str, Query(max_length=200)] = "", kind: Annotated[str | None, Query(max_length=CODE)] = None,
                  limit: Annotated[int, Query(ge=1, le=100)] = 50, offset: Annotated[int, Query(ge=0, le=100_000)] = 0) -> dict:
    stmt = select(IPTitle).where(IPTitle.meta["visibility"].as_string() == "public")
    if kind:
        stmt = stmt.where(IPTitle.item_kind == kind)
    for word in q.split()[:8]:
        stmt = stmt.where(IPTitle.title.icontains(word, autoescape=True))
    rows = db.execute(stmt.order_by(IPTitle.created_at.desc(), IPTitle.id).limit(2000)).scalars()
    seen = [t for t in rows if TT.can_view(db, t, p.user_id)]
    return _list(db, seen[offset:offset + limit], p)


@router.get("/groups/{group_id}/titles")
def group_titles(group_id: str, p: Me, db: DB) -> dict:
    if not is_member(db, group_id, p.user_id):
        raise NotFound("group not found")
    rows = db.execute(select(IPTitle).where(IPTitle.group_id == group_id).order_by(IPTitle.created_at.desc()).limit(500)).scalars()
    return _list(db, [t for t in rows if TT.can_view(db, t, p.user_id)], p)


# ---- one title ------------------------------------------------------------------------------------------------------
@router.post("/titles")
def create_title(body: TitleIn, p: Human, db: DB) -> dict:
    meta = {"contributor_ids": body.contributor_ids, "ownership_basis": body.ownership_basis,
            "vault_entry_ids": body.vault_entry_ids, "visibility": body.visibility, "patent_safe": body.patent_safe}
    if body.ledger_subject_id:
        meta["ledger_subject_id"] = body.ledger_subject_id
    if body.visibility == "public":
        disclosure_check("public", body.acknowledge_disclosure)
    try:
        _check_named(db, p, {*body.contributor_ids, *(o.user_id for o in body.owners or [] if o.user_id)})
        t = TT.create_title(db, p.user_id, body.item_kind, body.title, body.sha256,
                            [o.model_dump() for o in body.owners] if body.owners is not None else None, body.group_id, meta)
    except (ValueError, PermissionError) as exc:
        raise _bad(exc) from exc
    return views.title_dict(db, t, p.user_id)


@router.get("/titles/{title_id}")
def get_title(title_id: str, p: Me, db: DB) -> dict:
    return _show(db, title_id, p)


@router.patch("/titles/{title_id}")
def edit_title(title_id: str, body: TitlePatch, p: Human, db: DB) -> dict:
    """Name, visibility, patent-safe mode. Going public waits for the other owners once they have co-signed."""
    t = TT.lock(db, _owned(db, title_id, p))
    change = None
    try:
        if body.visibility == "public" and TT.visibility_of(t) != "public":
            disclosure_check("public", body.acknowledge_disclosure)
            optional.check_public_text(body.title or t.title, t.ownership_basis)
            titlepage.edit(db, t, body.title, None, body.patent_safe, None, p.user_id)
            change = changes.propose(db, t, p.user_id, "public", {})
        else:
            titlepage.edit(db, t, body.title, body.visibility, body.patent_safe, body.acknowledge_disclosure, p.user_id)
    except ValueError as exc:
        raise _bad(exc) from exc
    return {**_show(db, title_id, p), "change": changes.to_dict(db, change, p.user_id) if change else None}


@router.delete("/titles/{title_id}", status_code=204)
def delete_title(title_id: str, p: Human, db: DB) -> None:
    try:
        titlepage.remove(db, _viewable(db, title_id, p), p.user_id)
    except PermissionError as exc:
        raise _bad(exc) from exc


@router.post("/titles/{title_id}/versions")
def add_version(title_id: str, body: VersionIn, p: Human, db: DB) -> dict:
    t = _owned(db, title_id, p)
    sha = body.sha256.lower()
    try:
        if not HEX64.match(sha):
            raise ValueError("sha256 must be 64 hex characters")
        TT.new_version(db, t, p.user_id, sha, body.note)
    except ValueError as exc:
        raise _bad(exc) from exc
    return _show(db, title_id, p)


@router.post("/titles/{title_id}/cosign")
def cosign(title_id: str, p: Human, db: DB) -> dict:
    try:
        TT.cosign(db, _viewable(db, title_id, p), p.user_id)
    except PermissionError as exc:
        raise Forbidden(str(exc)) from exc
    return _show(db, title_id, p)


@router.post("/titles/{title_id}/leave", status_code=204)
def leave(title_id: str, p: Human, db: DB) -> None:
    """A listed person: take my name off."""
    try:
        TT.leave(db, _viewable(db, title_id, p), p.user_id)
    except PermissionError as exc:
        raise _bad(exc) from exc


@router.post("/titles/{title_id}/dispute")
def dispute(title_id: str, body: DisputeIn, p: Human, db: DB) -> dict:
    t = _viewable(db, title_id, p)
    if not (TT.is_party(t, p.user_id) or (t.group_id and is_member(db, t.group_id, p.user_id))):
        raise Forbidden("only owners, contributors or group members can dispute")
    TT.dispute(db, t, p.user_id, body.statement)
    return _show(db, title_id, p)


@router.post("/titles/{title_id}/dispute/withdraw")
def withdraw_dispute(title_id: str, p: Human, db: DB) -> dict:
    TT.close_dispute(db, _viewable(db, title_id, p), by=p.user_id)
    return _show(db, title_id, p)


@router.post("/titles/{title_id}/objections")
def object_from_outside(title_id: str, body: DisputeIn, p: Human, db: DB) -> dict:
    """Someone not on a public title says it is wrong: the people on it are told; its status does not change."""
    t = _viewable(db, title_id, p)
    if TT.is_insider(db, t, p.user_id):
        raise HTTPException(status_code=409, detail="you are part of this title; use dispute instead")
    TT.objection(db, t, p.user_id, body.statement)
    return {"title_id": title_id, "sent": True}


@router.post("/titles/{title_id}/derived-from")
def add_edge(title_id: str, body: EdgeIn, p: Human, db: DB) -> dict:
    t = _owned(db, title_id, p)
    if body.parent_title_id and db.get(IPTitle, body.parent_title_id) is not None \
            and not TT.can_view(db, db.get(IPTitle, body.parent_title_id), p.user_id):  # type: ignore[arg-type]
        raise NotFound("parent title not found")
    try:
        e = licensing.add_edge(db, t, p.user_id, body.parent_title_id, body.external, body.licence, body.evidence,
                               body.consent_ref, strict=True)
    except ValueError as exc:
        raise _bad(exc) from exc
    return licensing.edge_dict(e)


@router.delete("/titles/{title_id}/derived-from/{edge_id}", status_code=204)
def delete_edge(title_id: str, edge_id: str, p: Human, db: DB) -> None:
    try:
        licensing.remove_edge(db, _owned(db, title_id, p), edge_id, p.user_id)
    except ValueError as exc:
        raise NotFound(str(exc)) from exc


@router.get("/titles/{title_id}/terms")
def terms_history(title_id: str, p: Me, db: DB) -> dict:
    """Everyone on or near the title sees all versions; others only what is in force (older text may be from before
    the title was public)."""
    t = _viewable(db, title_id, p)
    rows = licensing.terms_history(db, title_id)
    return {"terms": rows if TT.is_insider(db, t, p.user_id) else [r for r in rows if r and r["active"]]}


@router.post("/titles/{title_id}/terms")
def attach_terms(title_id: str, body: TermsIn, p: Human, db: DB) -> dict:
    """Applied at once, or (with `change` set) once the other owners who co-signed agree."""
    t = _owned(db, title_id, p)
    try:
        if body.expires_on and T._day(body.expires_on) < T._day(None):
            raise ValueError("the end date has already passed")
        if TT.visibility_of(t) == "public" and (body.custom_text or "").strip():
            disclosure_check("public", body.acknowledge_disclosure)
        c = changes.propose(db, t, p.user_id, "terms", body.model_dump(exclude={"acknowledge_disclosure"}))
    except ValueError as exc:
        raise _bad(exc) from exc
    return {**(licensing.terms_dict(licensing.active_terms(db, title_id)) or {}),
            "change": changes.to_dict(db, c, p.user_id) if c.status == "open" else None}


# ---- history and trail ----------------------------------------------------------------------------------------------
@router.get("/titles/{title_id}/history")
def history(title_id: str, p: Me, db: DB) -> dict:
    t = _viewable(db, title_id, p)
    rows = views.history(db, t, p.user_id)
    return {"history": rows, "people": people.names(db, {h["actor_id"] for h in rows}), "statement": TT.TITLE_STATEMENT}


@router.get("/items/{item_id}/trail")
def trail(item_id: str, p: Me, db: DB) -> dict:
    _viewable_any(db, item_id, p)
    return TR.named_trail(db, item_id, p.user_id)


@router.get("/items/{item_id}/trail/export", dependencies=[Depends(exports_open)])
def trail_export(item_id: str, p: Me, db: DB) -> dict:
    _viewable_any(db, item_id, p)
    return TR.export_trail(db, item_id, p.user_id)


def _viewable_any(db: Session, item_id: str, p: Principal) -> None:
    if db.get(IPTitle, item_id) is not None:
        _viewable(db, item_id, p)
        return
    from . import service
    from .models import IPRecord

    rec = db.get(IPRecord, item_id)
    if rec is None or not service.can_view(db, rec, p.user_id):
        raise NotFound("item not found")


from . import change_routes as _change_routes

router.include_router(_change_routes.router)
