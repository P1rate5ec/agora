"""Routes for Race Radar. Group routes need membership (404 otherwise); admins add, delete and consent. No scores."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_member_human
from agora.core.db import get_db
from agora.modules.staffaudit import api as staffaudit

from . import api, overlaps, source
from . import service as svc

router = APIRouter(prefix="/raceradar", tags=["raceradar"])


class FingerprintIn(BaseModel):
    keyword_hashes: list[str] = Field(max_length=svc.MAX_WORDS)
    phrase_hashes: list[str] = Field(default_factory=list, max_length=svc.MAX_PAIRS)
    categories: list[str] = Field(default_factory=list, max_length=5)
    label: str = Field(default="", max_length=80)
    blind: bool = False


class ConsentIn(BaseModel):
    agree: bool


class DismissIn(BaseModel):
    dismissed: bool = True


@router.get("/config")
def config(p: Principal = Depends(require_member_human)) -> dict:
    return {"min_words": svc.MIN_WORDS, "min_matched_words": svc.MIN_BLIND_WORDS, "max_words": svc.MAX_WORDS,
            "max_pairs": svc.MAX_PAIRS, "max_drafts": svc.MAX_ACTIVE, "max_matched_drafts": svc.MAX_ACTIVE_BLIND,
            "match_after_days": overlaps.MATURITY.days, "consent_days": overlaps.CONSENT_WINDOW.days,
            "preprints_live": not source.get_source().fake, "disclaimer": svc.DISCLAIMER}


@router.post("/groups/{group_id}/fingerprints")
def register(group_id: str, body: FingerprintIn,
             p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return svc.register(db, group_id, p.user_id, body.keyword_hashes, body.phrase_hashes, body.categories,
                        body.label, body.blind)


@router.get("/groups/{group_id}/fingerprints")
def fingerprints(group_id: str, p: Principal = Depends(require_member_human),
                 db: Session = Depends(get_db)) -> list[dict]:
    return svc.list_fingerprints(db, group_id, p.user_id)


@router.delete("/fingerprints/{fingerprint_id}")
def delete(fingerprint_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return svc.delete_fingerprint(db, fingerprint_id, p.user_id)


@router.get("/groups/{group_id}/alerts")
def alerts(group_id: str, dismissed: bool = False, limit: int = Query(20, ge=1, le=100),
           offset: int = Query(0, ge=0, le=100_000), p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    return svc.alerts(db, group_id, p.user_id, dismissed, limit, offset)


@router.post("/alerts/{alert_id}/dismiss")
def dismiss(alert_id: str, body: DismissIn, p: Principal = Depends(require_member_human),
            db: Session = Depends(get_db)) -> dict:
    return svc.dismiss(db, alert_id, p.user_id, body.dismissed)


@router.get("/groups/{group_id}/overlaps")
def matches(group_id: str, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100_000),
            p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> list[dict]:
    return overlaps.overlaps(db, group_id, p.user_id, limit, offset)


@router.post("/groups/{group_id}/overlaps/{overlap_id}/consent")
def consent(group_id: str, overlap_id: str, body: ConsentIn, p: Principal = Depends(require_member_human),
            db: Session = Depends(get_db)) -> dict:
    return overlaps.consent(db, overlap_id, group_id, p.user_id, body.agree)


@router.get("/admin/stats")
def stats(p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> dict:
    return api.stats(db)


@router.post("/admin/run-daily")
def run_daily(p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> dict:
    staffaudit.record(db, p, "raceradar.run_daily", (), ("raceradar", None))
    return api.run_daily(db)
