"""Staff routes for the emergency freeze (freeze.py) and kept evidence (evidence.py), included into /v1/moderation."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.db import get_db
from agora.modules.staffaudit import api as staffaudit

from . import evidence, freeze, service

router = APIRouter()


class FreezeIn(BaseModel):
    reason: str = Field(min_length=freeze.MIN_REASON, max_length=2000)  # the member reads it


class LiftIn(BaseModel):
    note: str = Field(default="", max_length=2000)


class KeepIn(BaseModel):
    reason: str = Field(min_length=10, max_length=500)


class ReadIn(BaseModel):
    reason: str = Field(min_length=10, max_length=500)
    grant_id: str | None = Field(default=None, max_length=64)


class ExtendIn(BaseModel):
    days: int = Field(ge=1, le=365)
    reason: str = Field(min_length=10, max_length=500)


# ---- emergency freeze
@router.get("/freeze")
def freeze_status(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict[str, Any]:
    """{allowed, who: off|admin|moderator, hours, left_today}: may I use the freeze, and how long does it last."""
    return freeze.status(db, p.user_id, p.is_admin)


@router.post("/users/{user_id}/freeze", status_code=201)
def start_freeze(user_id: str, body: FreezeIn, p: Principal = Depends(staffaudit.staff_human),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    act = freeze.freeze(db, p.user_id, p.is_admin, user_id, body.reason)
    staffaudit.record(db, p, "moderation.freeze", [user_id], ("user", user_id), body.reason)
    return {"user_id": user_id, "status": "frozen", "until": act.expires_at, "content": "hidden", "report_id": act.report_id}


@router.post("/users/{user_id}/unfreeze")
def end_freeze(user_id: str, body: LiftIn | None = None, p: Principal = Depends(staffaudit.staff_human),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    note = body.note if body else ""
    freeze.lift(db, p.user_id, p.is_admin, user_id, note)
    staffaudit.record(db, p, "moderation.unfreeze", [user_id], ("user", user_id), note)
    return {"user_id": user_id, "status": "active"}


# ---- kept evidence
@router.post("/queue/{report_id}/keep", status_code=201)
def keep_evidence(report_id: str, body: KeepIn, p: Principal = Depends(staffaudit.staff_human),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    """Keep a copy for a report the reporter did not mark as serious. Answers without the content."""
    if not service.allow_action(db, p.user_id, "evidence.keep", 20, 86400):
        raise HTTPException(429, "too many copies kept today")
    row = evidence.keep_for_report(db, report_id, p.user_id, body.reason)
    return staffaudit.audited(db, p, "moderation.evidence_keep", evidence.view(row), ("evidence", row.id), body.reason)


@router.get("/evidence")
def list_evidence(limit: int = 100, offset: int = 0, p: Principal = Depends(staffaudit.admin_human),
                  db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """What is held and until when, never the content."""
    staffaudit.record(db, p, "moderation.evidence_list", [], ("evidence", None))
    return evidence.listing(db, limit, offset)


@router.post("/evidence/{evidence_id}/read")
def read_evidence(evidence_id: str, body: ReadIn, p: Principal = Depends(staffaudit.admin_human),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    subject = evidence.subject_of(db, evidence_id, p.user_id)
    staffaudit.break_glass(db, p, "moderation.evidence_read", [subject] if subject else [], ("evidence", evidence_id),
                           body.reason, body.grant_id)
    return evidence.read(db, evidence_id, p.user_id, body.reason)


@router.post("/evidence/{evidence_id}/extend")
def extend_evidence(evidence_id: str, body: ExtendIn, p: Principal = Depends(staffaudit.admin_human),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    row = evidence.extend(db, evidence_id, p.user_id, body.days, body.reason)
    staffaudit.record(db, p, "moderation.evidence_extend", [], ("evidence", evidence_id), body.reason)
    return evidence.view(row)
