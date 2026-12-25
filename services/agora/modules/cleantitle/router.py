from __future__ import annotations

import os
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human, require_member_human
from agora.core.db import get_db
from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.notify import notify
from agora.core.release_gate import FeatureUnavailable
from agora.fieldlimits import ID, TEXT

from . import service
from .models import CleanReport

CHECKS_PER_HOUR = 60


def _flag() -> None:
    if os.environ.get("AGORA_FLAG_CLEANTITLE", "0") != "1":
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(prefix="/cleantitle", tags=["cleantitle"], dependencies=[Depends(_flag)])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_member_human)]
Adult = Annotated[Principal, Depends(require_adult_human)]
FINISHED = {"cancelled", "completed", "refunded", "expired", "resolved"}


class CheckIn(BaseModel):
    item_id: str = Field(max_length=ID)
    purpose: str = Field("commercial", max_length=TEXT)
    field: str | None = Field(default=None, max_length=300)
    on: str | None = Field(None, max_length=TEXT)
    derivative: bool = True


class AttachIn(BaseModel):
    deal_id: str = Field(min_length=1, max_length=64)


def _can_view_title(db: Session, title_id: str, user_id: str) -> bool:
    from agora.modules.ipregistry import api as ip

    return ip.get_title(db, title_id, user_id) is not None


def _deal(db: Session, deal_id: str, user_id: str) -> dict[str, Any]:
    """The deal, for a party to it. A deal of others, an unknown id and an unreadable deal all look the same."""
    try:
        from agora.modules.escrow import api as escrow_api

        deal = escrow_api.deal_status(db, deal_id)
    except (ImportError, FeatureUnavailable):
        raise Conflict("deals are not available right now") from None
    except Exception:  # noqa: BLE001 - unknown deal
        raise NotFound("deal not found") from None
    if user_id not in {deal.get("created_by"), deal.get("seller_id"), deal.get("buyer_id")}:
        raise NotFound("deal not found")
    return deal


def _party_to(db: Session, deal_id: str | None, user_id: str) -> bool:
    try:
        return bool(deal_id) and bool(_deal(db, deal_id or "", user_id))
    except HTTPException:
        return False


def _report(db: Session, report_id: str, p: Principal) -> CleanReport:
    """A report shows what its requester could see, so it is theirs, and the other side's once it is on a deal."""
    row = db.get(CleanReport, report_id)
    if row is None or not (row.requested_by == p.user_id or _party_to(db, row.deal_id, p.user_id)):
        raise NotFound("report not found")
    return row


def _show(db: Session, row: CleanReport, p: Principal) -> dict:
    reasons = service.stale_reasons(db, row)
    return {**service.to_dict(row), "mine": row.requested_by == p.user_id, "out_of_date": bool(reasons), "out_of_date_reasons": reasons,
            "can_open_item": _can_view_title(db, row.title_id, p.user_id)}


@router.post("/check")
def check(body: CheckIn, p: Me, db: DB) -> dict:
    """Anyone who can see the title may check it (agents too: it only reads declarations)."""
    from agora.modules.moderation import api as moderation

    if not _can_view_title(db, body.item_id, p.user_id):
        raise NotFound("title not found")
    if not moderation.allow_action(db, p.user_id, "cleantitle.check", CHECKS_PER_HOUR, 3600):
        raise HTTPException(status_code=429, detail="too many checks; try again later")
    use = {"purpose": body.purpose, "field": (body.field or "").strip() or None, "on": body.on, "derivative": body.derivative}
    try:
        row = service.check(db, body.item_id, use, p.user_id, viewer_id=p.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _show(db, row, p)


@router.get("/reports")
def my_reports(p: Me, db: DB, limit: Annotated[int, Query(ge=1, le=100)] = 50, offset: Annotated[int, Query(ge=0, le=100_000)] = 0) -> dict:
    rows = db.execute(select(CleanReport).where(CleanReport.requested_by == p.user_id)
                      .order_by(CleanReport.created_at.desc(), CleanReport.id).limit(limit).offset(offset)).scalars().all()
    return {"reports": [_show(db, r, p) for r in rows], "statement": service.STATEMENT}


@router.get("/reports/{report_id}")
def get_report(report_id: str, p: Me, db: DB) -> dict:
    return _show(db, _report(db, report_id, p), p)


@router.delete("/reports/{report_id}", status_code=204)
def delete_report(report_id: str, p: Human, db: DB) -> None:
    row = _report(db, report_id, p)
    if row.requested_by != p.user_id:
        raise Forbidden("only the person who ran the check can delete it")
    if row.deal_id:
        raise Conflict("this report is part of a deal and stays")
    db.delete(row)


@router.get("/items/{item_id}/reports")
def item_reports(item_id: str, p: Me, db: DB) -> dict:
    """History of my checks of this item, and reports about it on deals I am part of."""
    rows = db.execute(select(CleanReport).where(CleanReport.title_id == item_id)
                      .order_by(CleanReport.created_at.desc()).limit(500)).scalars().all()
    mine = [r for r in rows if r.requested_by == p.user_id or (r.deal_id and _party_to(db, r.deal_id, p.user_id))]
    if not mine and not _can_view_title(db, item_id, p.user_id):
        raise NotFound("title not found")
    return {"reports": [_show(db, r, p) for r in mine[:100]], "statement": service.STATEMENT}


@router.get("/deals/{deal_id}/reports")
def deal_reports(deal_id: str, p: Me, db: DB) -> dict:
    """Reports attached to a deal, for its parties."""
    _deal(db, deal_id, p.user_id)
    return {"reports": [_show(db, r, p) for r in service.for_deal(db, deal_id)], "statement": service.STATEMENT}


@router.post("/reports/{report_id}/attach")
def attach(report_id: str, body: AttachIn, p: Adult, db: DB) -> dict:
    """Attach a report to a deal of mine. The other side can then read it, including names of sources only I could see."""
    row = _report(db, report_id, p)
    if row.requested_by != p.user_id:
        raise Forbidden("only the person who ran the check can attach it")
    deal = _deal(db, body.deal_id, p.user_id)
    if row.deal_id != body.deal_id:
        if deal.get("state") in FINISHED:
            raise Conflict("this deal is finished")
        if service.stale_reasons(db, row):
            raise Conflict("the item changed since this check; run it again first")
    fresh = row.deal_id is None
    service.attach_to_deal(db, row, body.deal_id)
    if fresh:
        for uid in {deal.get("buyer_id"), deal.get("seller_id")} - {None, p.user_id}:
            notify(db, uid, "cleantitle.report_attached", "A Clean Title report was added to your deal",
                   "It lists what the item is built on and any conflicts with the planned use.",
                   {"deal_id": body.deal_id, "report_id": row.id})
    return _show(db, row, p)
