"""Routes for records (the Trail layer). Titles and Terms: title_routes.py (feature-flagged)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_member_human
from agora.core.db import get_db
from agora.core.errors import Forbidden, NotFound
from agora.core.groups import is_member
from agora.fieldlimits import CODE, ID, ITEMS, ROWS, Id, Text
from agora.modules.tripwire.api import exports_open

from . import optional, people, service, versions
from . import title_routes as _title_routes
from .models import IPRecord

router = APIRouter(prefix="/ipregistry", tags=["ipregistry"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_member_human)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


class ContributorIn(BaseModel):
    user_id: str | None = Field(None, max_length=ID)
    name: str = Field(default="", max_length=200)
    roles: list[Text] = Field(default_factory=list, max_length=ITEMS)
    ledger_contribution_ids: list[Id] = Field(default_factory=list, max_length=ROWS)


class RecordIn(BaseModel):
    kind: str = Field(max_length=CODE)
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=20000)
    sha256: str = Field(min_length=64, max_length=64)
    license: str = Field(max_length=CODE)
    license_text: str | None = Field(default=None, max_length=50000)
    contributors: list[ContributorIn] = Field(default_factory=list, max_length=ITEMS)
    visibility: str = Field("private", max_length=CODE)
    group_id: str | None = Field(None, max_length=ID)
    ledger_subject_kind: str | None = Field(None, max_length=CODE)
    ledger_subject_id: str | None = Field(None, max_length=ID)
    patent_safe: bool = False
    acknowledge_disclosure: bool | None = None


class RecordPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    description: str | None = Field(None, max_length=20000)
    license: str | None = Field(None, max_length=CODE)
    license_text: str | None = Field(None, max_length=50000)
    contributors: list[ContributorIn] | None = Field(None, max_length=ITEMS)
    patent_safe: bool | None = None
    acknowledge_disclosure: bool | None = None  # needed when words on a public record change


class VisibilityIn(BaseModel):
    visibility: str = Field(max_length=CODE)
    group_id: str | None = Field(None, max_length=ID)
    # What the person answered to the "going public can end patent rights" question. Going public needs a yes.
    acknowledge_disclosure: bool | None = None


class VersionIn(BaseModel):
    sha256: str = Field(min_length=64, max_length=64)
    note: str = Field("", max_length=1000)


def _viewable(db: Session, record_id: str, p: Principal) -> IPRecord:
    rec = db.get(IPRecord, record_id)
    if rec is None or not service.can_view(db, rec, p.user_id):
        raise NotFound("record not found")
    return rec


def _own(db: Session, record_id: str, p: Principal) -> IPRecord:
    q = select(IPRecord).where(IPRecord.id == record_id).execution_options(populate_existing=True)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()
    rec = db.execute(q).scalar_one_or_none()
    if rec is None or rec.owner_id != p.user_id:
        raise NotFound("record not found")
    return rec


def _bad(exc: Exception) -> HTTPException:
    return Forbidden(str(exc)) if isinstance(exc, PermissionError) else HTTPException(status_code=422, detail=str(exc))


def _check_people(db: Session, p: Principal, listed: list[ContributorIn], already: set[str] = frozenset()) -> None:  # type: ignore[assignment]
    ids = {c.user_id for c in listed if c.user_id} - {p.user_id} - already
    people.check_humans(db, ids)
    if any(not optional.may_name(db, p.user_id, i) for i in ids):
        raise ValueError("someone you listed cannot be added; use their name only")


def _show(db: Session, rec: IPRecord, p: Principal) -> dict:
    return service.to_dict(db, rec, include_ledger=True, viewer_id=p.user_id)


@router.get("/settings")
def settings(_: Me) -> dict:
    """Which layers are switched on, and the words the pages must show."""
    return {"titles_enabled": _title_routes.titles_enabled(), "kinds": list(service.KINDS), "licenses": service.LICENSES,
            "disclosure_warning": service.DISCLOSURE_WARNING, "statement": service.STATEMENT}


@router.post("/records")
def create_record(body: RecordIn, p: Human, db: DB) -> dict:
    meta = {k: v for k, v in {"ledger_subject_kind": body.ledger_subject_kind, "ledger_subject_id": body.ledger_subject_id,
                              "patent_safe": body.patent_safe}.items() if v}
    service.disclosure_check(body.visibility, body.acknowledge_disclosure)
    try:
        _check_people(db, p, body.contributors)
        rec = service.register(db, p.user_id, body.kind, body.title, body.sha256, body.license,
                               [c.model_dump() for c in body.contributors], meta, description=body.description,
                               visibility=body.visibility, group_id=body.group_id, license_text=body.license_text)
    except (ValueError, PermissionError) as exc:
        raise _bad(exc) from exc
    return _show(db, rec, p)


def _page(db: Session, rows: list[IPRecord], p: Principal) -> dict:
    return {"statement": service.STATEMENT, "records": [service.to_dict(db, r, viewer_id=p.user_id) for r in rows]}


@router.get("/records")
def my_records(p: Me, db: DB, limit: Limit = 200, offset: Offset = 0) -> dict:
    rows = db.execute(select(IPRecord).where(IPRecord.owner_id == p.user_id)
                      .order_by(IPRecord.created_at.desc(), IPRecord.id).limit(limit).offset(offset)).scalars().all()
    return _page(db, list(rows), p)


@router.get("/records/shared")
def records_listing_me(p: Me, db: DB) -> dict:
    """Records of others that list me as a contributor, and records licensed to me through a deal."""
    ids = people.items_of(db, p.user_id, "record")
    rows = db.execute(select(IPRecord).where(IPRecord.id.in_(ids), IPRecord.owner_id != p.user_id)
                      .order_by(IPRecord.created_at.desc())).scalars()
    return _page(db, [r for r in rows if service.can_view(db, r, p.user_id)], p)


@router.get("/public")
def public_records(p: Me, db: DB, q: Annotated[str, Query(max_length=200)] = "", kind: Annotated[str | None, Query(max_length=CODE)] = None,
                   license: Annotated[str | None, Query(max_length=CODE)] = None, limit: int = 50, offset: Offset = 0) -> dict:
    return _page(db, service.public_page(db, p.user_id, q, kind, license, min(max(limit, 1), 200), offset), p)


@router.get("/groups/{group_id}")
def group_records(group_id: str, p: Me, db: DB) -> dict:
    if not is_member(db, group_id, p.user_id):
        raise NotFound("group not found")
    rows = db.execute(select(IPRecord).where(IPRecord.group_id == group_id,
                                             or_(IPRecord.visibility == "group", IPRecord.visibility == "public"))
                      .order_by(IPRecord.created_at.desc()).limit(500)).scalars().all()
    return _page(db, list(rows), p)


@router.get("/records/{record_id}")
def get_record(record_id: str, p: Me, db: DB) -> dict:
    return _show(db, _viewable(db, record_id, p), p)


@router.patch("/records/{record_id}")
def edit_record(record_id: str, body: RecordPatch, p: Human, db: DB) -> dict:
    """Title, description, terms, contributors, patent-safe mode. The fingerprint never changes; add a version instead."""
    rec = _own(db, record_id, p)
    try:
        if body.contributors is not None:
            _check_people(db, p, body.contributors, {c["user_id"] for c in rec.contributors or [] if c.get("user_id")})
        service.edit(db, rec, body.title, body.description, body.license, body.license_text,
                     [c.model_dump() for c in body.contributors] if body.contributors is not None else None, body.patent_safe,
                     body.acknowledge_disclosure)
    except ValueError as exc:
        raise _bad(exc) from exc
    return _show(db, rec, p)


@router.delete("/records/{record_id}", status_code=204)
def delete_record(record_id: str, p: Human, db: DB) -> None:
    """The page goes for everyone. The bare fingerprint stays in the append-only seal log."""
    service.remove(db, _own(db, record_id, p))


@router.post("/records/{record_id}/versions")
def add_version(record_id: str, body: VersionIn, p: Human, db: DB) -> dict:
    rec = _own(db, record_id, p)
    sha = body.sha256.lower()
    try:
        if not service.HEX64.match(sha):
            raise ValueError("sha256 must be 64 hex characters")
        versions.add(db, rec, sha, body.note, p.user_id, f"ip_{rec.kind}")
    except ValueError as exc:
        raise _bad(exc) from exc
    return _show(db, rec, p)


def _answer(db: Session, record_id: str, p: Principal, yes: bool) -> IPRecord:
    rec = _viewable(db, record_id, p)
    if db.get_bind().dialect.name == "postgresql":  # two contributors answering at once are both kept
        db.execute(select(IPRecord.id).where(IPRecord.id == rec.id).with_for_update())
    db.refresh(rec)
    try:
        return service.answer(db, rec, p.user_id, yes)
    except PermissionError as exc:
        raise _bad(exc) from exc


@router.post("/records/{record_id}/confirm")
def confirm_contributor(record_id: str, p: Human, db: DB) -> dict:
    """A listed contributor: yes, that was me."""
    return _show(db, _answer(db, record_id, p, True), p)


@router.post("/records/{record_id}/leave", status_code=204)
def leave_record(record_id: str, p: Human, db: DB) -> None:
    """A listed contributor: take my name off."""
    _answer(db, record_id, p, False)


@router.patch("/records/{record_id}/visibility")
def set_visibility(record_id: str, body: VisibilityIn, p: Human, db: DB) -> dict:
    rec = _own(db, record_id, p)
    try:
        service.set_visibility(db, rec, body.visibility, body.group_id, body.acknowledge_disclosure)
    except (ValueError, PermissionError) as exc:
        raise _bad(exc) from exc
    return _show(db, rec, p)


@router.get("/records/{record_id}/export", dependencies=[Depends(exports_open)])
def export_record(record_id: str, p: Me, db: DB) -> dict:
    """Record bundle (JSON + seal proof) for a patent attorney. Owner and listed contributors only."""
    rec = _viewable(db, record_id, p)
    if not service.is_party(rec, p.user_id):
        raise Forbidden("only the owner and contributors can export")
    return service.export_bundle(db, rec, p.user_id)


router.include_router(_title_routes.router)  # Titles / Terms / Trail (feature-flagged)
