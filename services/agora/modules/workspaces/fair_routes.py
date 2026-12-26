"""Routes for usage-based shares, sponsors and the pay-it-forward pool (included by router.py)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db
from agora.fieldlimits import ID, LINE
from agora.modules.staffaudit import api as staffaudit

from . import fairshare, service
from .access import AdultHuman, member_ws, sponsors_on

router = APIRouter()
SPONSORS = [Depends(sponsors_on)]


class UsageIn(BaseModel):
    usage: dict[str, int] = Field(max_length=2000)
    period: int | None = None


class SponsorIn(BaseModel):
    beneficiary_user_id: str = Field(max_length=ID)
    max_monthly_minor: int


class AmountIn(BaseModel):
    amount_minor: int
    request_id: str | None = Field(None, max_length=ID, description="your own id for this donation: sending it twice "
                                                                    "donates once")


class GrantIn(BaseModel):
    workspace_id: str = Field(max_length=ID)
    amount_minor: int
    reason: str = Field("", max_length=LINE)


@router.put("/{workspace_id}/usage")
def put_usage(workspace_id: str, body: UsageIn, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True, live=True)
    return fairshare.record_usage(db, ws, p.user_id, body.usage, body.period)


@router.get("/{workspace_id}/usage")
def get_usage(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    return fairshare.usage_view(db, member_ws(db, workspace_id, p.user_id))


@router.get("/{workspace_id}/sponsors", dependencies=SPONSORS)
def list_sponsors(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    return {"sponsorships": fairshare.list_sponsorships(db, member_ws(db, workspace_id, p.user_id), p.user_id)}


@router.post("/{workspace_id}/sponsors", status_code=201, dependencies=SPONSORS)
def add_sponsor(workspace_id: str, body: SponsorIn, p: AdultHuman, db: Session = Depends(get_db)):
    ws = member_ws(db, workspace_id, p.user_id, live=True)
    s = fairshare.add_sponsorship(db, ws, p.user_id, body.beneficiary_user_id, body.max_monthly_minor)
    return {"id": s.id, "max_monthly_minor": s.max_monthly_minor}


@router.delete("/{workspace_id}/sponsors/{sponsorship_id}", dependencies=SPONSORS)
def revoke_sponsor(workspace_id: str, sponsorship_id: str, db: Session = Depends(get_db),
                   p: Principal = Depends(require_human)):
    fairshare.revoke_sponsorship(db, member_ws(db, workspace_id, p.user_id), sponsorship_id, p.user_id)
    return {"revoked": True}


@router.post("/{workspace_id}/sponsors/settle", dependencies=SPONSORS)
def settle(workspace_id: str, p: AdultHuman, db: Session = Depends(get_db)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True, live=True)
    return {"settled": fairshare.settle_sponsors(db, ws, p.user_id)}


@router.post("/pool/donate", dependencies=SPONSORS)
def donate(body: AmountIn, p: AdultHuman, db: Session = Depends(get_db)):
    return {"ok": fairshare.pool_donate(db, p.user_id, body.amount_minor, request_id=body.request_id),
            "note": "A ledger record in your wallet; Agora never holds the money (the payment processor does)."}


@router.post("/pool/grant", dependencies=SPONSORS)
def grant(body: GrantIn, db: Session = Depends(get_db), p: Principal = Depends(staffaudit.admin_human)):
    staffaudit.record(db, p, "workspaces.pool_grant", [], ("workspace", body.workspace_id), body.reason)
    return {"ok": fairshare.pool_grant(db, service.get_workspace(db, body.workspace_id), p.user_id,
                                       body.amount_minor, body.reason)}
