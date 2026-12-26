from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Annotated, Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db
from agora.core.errors import Forbidden, NotFound
from agora.fieldlimits import CODE, HASH, ID
from agora.modules.tripwire.api import exports_open

from . import access, canonical, exports, sealing, service, verify
from .models import HHAIUse, HHEntry, HHRecord


def _flag() -> None:
    if os.environ.get("AGORA_FLAG_HUMANHAND", "0") != "1":
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(prefix="/humanhand", tags=["humanhand"], dependencies=[Depends(_flag)])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_human)]


class RecordIn(BaseModel):
    item_id: str = Field(default="", max_length=64)
    title: str = Field(min_length=1, max_length=300)
    group_id: str | None = Field(None, max_length=ID)


class EvidenceIn(BaseModel):
    type: str = Field(max_length=CODE)
    ref: str = Field(default="", max_length=200)
    sha256: str | None = Field(None, max_length=HASH)
    label: str = Field(default="", max_length=200)


class EntryIn(BaseModel):
    category: str = Field(max_length=CODE)
    user_id: str | None = Field(None, max_length=ID)
    happened_at: str = Field(min_length=4, max_length=32)
    summary: str = Field(default="", max_length=2000)
    evidence: list[EvidenceIn] = Field(default_factory=list, max_length=50)


class DisputeIn(BaseModel):
    reason: str = Field(default="", max_length=1000)


class AIUseIn(BaseModel):
    agent_or_model: str = Field(min_length=1, max_length=200)
    tasks: list[str] = Field(default_factory=list, max_length=30)


class VerifyIn(BaseModel):
    """Either the exported file (`record`) or only its fingerprint and signature, hashed on the device."""

    record: dict[str, Any] | None = None
    content_sha256: str | None = Field(None, max_length=HASH)
    signature: str | None = Field(None, max_length=128)


T = TypeVar("T")


def _do(fn: Callable[[], T]) -> T:
    try:
        return fn()
    except PermissionError as exc:
        raise Forbidden(str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _view(db: Session, record_id: str, p: Principal, lock: bool = False) -> HHRecord:
    r = service.lock(db, record_id) if lock else db.get(HHRecord, record_id)
    if r is None or not service.can_view(db, r, p.user_id):
        raise NotFound("record not found")
    return r


def _edit(db: Session, record_id: str, p: Principal) -> HHRecord:
    r = _view(db, record_id, p, lock=True)
    if not service.can_edit(db, r, p.user_id):
        raise Forbidden("only the record's creator or group members can edit it")
    return r


def _mine(db: Session, entry_id: str, p: Principal) -> HHEntry:
    e = db.get(HHEntry, entry_id)
    if e is None or e.user_id != p.user_id:
        raise NotFound("entry not found")
    return e


def _record(db: Session, r: HHRecord, p: Principal) -> dict:
    return service.record_dict(db, r, p.user_id)


@router.get("/categories")
def categories(p: Me) -> dict:
    return {"categories": service.CATEGORIES, "evidence_types": service.EVIDENCE_TYPES, "statement": service.STATEMENT}


@router.get("/pickables")
def pickables(p: Human, db: DB) -> dict:
    return access.pickables(db, p.user_id)


@router.get("/verify/key")
def verify_key() -> dict:
    return {"algorithm": "ed25519", "public_key": canonical.public_key_b64(), "signed": "agora-human-hand/v1|<sha256>"}


async def _one_reading(request: Request) -> None:
    """A file that uses a name twice reads differently in different programs, so it gets no verdict."""
    try:
        json.loads(await request.body(), object_pairs_hook=verify.no_repeats)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(status_code=422, detail="this file cannot be read in one way only") from exc


@router.post("/verify", dependencies=[Depends(_one_reading)])
def verify_record(body: VerifyIn, db: DB) -> dict:
    """Public-safe: says only whether what was sent is what Agora sealed."""
    if body.record is not None:
        return sealing.check(db, body.record)
    if not body.content_sha256:
        raise HTTPException(status_code=422, detail="send the exported record or its fingerprint")
    return sealing.lookup(db, body.content_sha256, body.signature)


@router.post("/records")
def create(body: RecordIn, p: Human, db: DB) -> dict:
    r = _do(lambda: service.create(db, p.user_id, body.item_id, body.title, body.group_id))
    return _record(db, r, p)


@router.get("/records")
def mine(p: Me, db: DB) -> dict:
    return {"records": [_record(db, r, p) for r in service.records_of(db, p.user_id)], "statement": service.STATEMENT}


@router.get("/records/{record_id}")
def get(record_id: str, p: Me, db: DB) -> dict:
    return _record(db, _view(db, record_id, p), p)


@router.delete("/records/{record_id}")
def delete(record_id: str, p: Human, db: DB) -> dict:
    r = _view(db, record_id, p, lock=True)
    _do(lambda: service.delete_draft(db, r, p.user_id))
    return {"deleted": True}


@router.post("/records/{record_id}/entries")
def add_entry(record_id: str, body: EntryIn, p: Human, db: DB) -> dict:
    """Entries naming someone else stay unconfirmed until that person confirms them."""
    r = _edit(db, record_id, p)
    e = _do(lambda: service.add_entry(db, r, p.user_id, body.category, body.user_id or p.user_id, body.happened_at,
                                      body.summary, [x.model_dump() for x in body.evidence]))
    return service.entry_dict(db, e, p.user_id)


@router.delete("/records/{record_id}/entries/{entry_id}")
def remove_entry(record_id: str, entry_id: str, p: Human, db: DB) -> dict:
    r = _view(db, record_id, p, lock=True)
    e = db.get(HHEntry, entry_id)
    if e is None or e.record_id != r.id:
        raise NotFound("entry not found")
    _do(lambda: service.remove_entry(db, r, e, p.user_id))
    return {"removed": True}


@router.post("/entries/{entry_id}/confirm")
def confirm(entry_id: str, p: Human, db: DB) -> dict:
    e = _mine(db, entry_id, p)
    return service.entry_dict(db, _do(lambda: service.confirm(db, e, p.user_id)), p.user_id)


@router.post("/entries/{entry_id}/dispute")
def dispute(entry_id: str, body: DisputeIn, p: Human, db: DB) -> dict:
    e = _mine(db, entry_id, p)
    return service.entry_dict(db, _do(lambda: service.dispute(db, e, p.user_id, body.reason)), p.user_id)


@router.post("/records/{record_id}/ai-uses")
def add_ai_use(record_id: str, body: AIUseIn, p: Human, db: DB) -> dict:
    r = _edit(db, record_id, p)
    return service.ai_dict(_do(lambda: service.add_ai_use(db, r, p.user_id, body.agent_or_model, body.tasks)))


@router.post("/records/{record_id}/ai-uses/import")
def import_audit(record_id: str, p: Human, db: DB) -> dict:
    r = _edit(db, record_id, p)
    rows = _do(lambda: service.import_agent_audit(db, r, p.user_id))
    return {"imported": [service.ai_dict(a) for a in rows]}


@router.delete("/records/{record_id}/ai-uses/{use_id}")
def remove_ai_use(record_id: str, use_id: str, p: Human, db: DB) -> dict:
    r = _edit(db, record_id, p)
    a = db.get(HHAIUse, use_id)
    if a is None or a.record_id != r.id:
        raise NotFound("entry not found")
    _do(lambda: service.draft(r))
    db.delete(a)
    return {"removed": True}


@router.post("/records/{record_id}/seal")
def seal(record_id: str, p: Human, db: DB) -> dict:
    r = _edit(db, record_id, p)
    return _record(db, _do(lambda: sealing.seal(db, r, p.user_id)), p)


@router.post("/records/{record_id}/amend")
def amend(record_id: str, p: Human, db: DB) -> dict:
    r = _edit(db, record_id, p)
    return _record(db, _do(lambda: service.amend(db, r, p.user_id)), p)


@router.get("/records/{record_id}/export/journal", dependencies=[Depends(exports_open)])
def export_journal(record_id: str, p: Me, db: DB) -> dict:
    return exports.journal_statement(db, _view(db, record_id, p), p.user_id)


@router.get("/records/{record_id}/export/inventorship", dependencies=[Depends(exports_open)])
def export_inventorship(record_id: str, p: Human, db: DB) -> dict:
    return exports.inventorship_bundle(db, _view(db, record_id, p), p.user_id)


@router.get("/records/{record_id}/export/record", dependencies=[Depends(exports_open)])
def export_record(record_id: str, p: Human, db: DB) -> dict:
    r = _view(db, record_id, p)
    return _do(lambda: sealing.export(db, r, p.user_id))


@router.get("/records/{record_id}/export/page", dependencies=[Depends(exports_open)])
def export_page(record_id: str, p: Human, db: DB) -> dict:
    return exports.page(db, _view(db, record_id, p), p.user_id)
