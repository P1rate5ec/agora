"""Routes for business and startup accounts (/v1/business). No route lists or searches members.
Seat holders' routes are in router_org.py."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human, require_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, TEXT
from agora.modules.staffaudit import api as staffaudit

from . import billing, intros, router_org, team
from . import outreach as O
from . import plans as P
from . import service as S
from .safety import allow

router = APIRouter(prefix="/business", tags=["business"])


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kind: str = Field("startup", max_length=CODE)
    tagline: str = Field(default="", max_length=200)
    about: str = Field(default="", max_length=5000)
    website: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=120)
    fields: list[str] = Field(default_factory=list, max_length=12)
    stage: str = Field("idea", max_length=TEXT)
    team_size: int = Field(default=1, ge=1, le=1_000_000)
    founded_year: int | None = Field(default=None, ge=1800, le=2100)
    looking_for: list[str] = Field(default_factory=list, max_length=6)


class OrgPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    tagline: str | None = Field(default=None, max_length=200)
    about: str | None = Field(default=None, max_length=5000)
    website: str | None = Field(default=None, max_length=300)
    location: str | None = Field(default=None, max_length=120)
    fields: list[str] | None = Field(default=None, max_length=12)
    stage: str | None = Field(None, max_length=TEXT)
    team_size: int | None = Field(default=None, ge=1, le=1_000_000)
    founded_year: int | None = Field(default=None, ge=1800, le=2100)
    looking_for: list[str] | None = Field(default=None, max_length=6)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


class AnswerIn(BaseModel):
    accept: bool


class OptInIn(BaseModel):
    categories: list[str] = Field(default_factory=list, max_length=6)
    paused: bool = False


class MuteIn(BaseModel):
    slug: str = Field(max_length=80)
    muted: bool = True


class CodeIn(BaseModel):
    code: str = Field(min_length=10, max_length=100)


class ReportIn(BaseModel):
    reason: Literal["impersonation", "scam", "spam", "harassment", "other"] = "other"
    details: str = Field(default="", max_length=500)


class StaffIn(BaseModel):
    verified: bool | None = None
    status: str | None = Field(None, max_length=CODE)
    reason: str = Field(default="", max_length=500)  # kept in the staff audit log


class PlanSetIn(BaseModel):
    plan: str = Field(max_length=CODE)
    cycle: str | None = Field(default=None, max_length=CODE)
    reason: str = Field(default="", max_length=500)


class RejectIn(BaseModel):
    reason: str = Field(default="", max_length=500)


# ----- any signed-in member -----

@router.get("/plans")
def plans(p: Principal = Depends(get_principal)) -> dict:
    return {"plans": P.public_plans(), "categories": list(P.CATEGORIES), "stages": list(P.STAGES),
            "never_for_sale": list(P.NEVER_FOR_SALE), "annual_months_charged": P.ANNUAL_MONTHS_CHARGED,
            "members_pay": 0}


@router.get("/directory")
def directory(kind: str | None = Query(None, max_length=16), field: str | None = Query(None, max_length=60),
              looking_for: str | None = Query(None, max_length=32), q: str | None = Query(None, max_length=100),
              limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100_000),
              p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return S.directory(db, kind, field, looking_for, q, limit, offset)


@router.get("/orgs/{slug}")
def org(slug: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return S.view_for(db, slug, p.user_id)


@router.post("/orgs/{slug}/report", status_code=201)
def report_org(slug: str, body: ReportIn, p: Principal = Depends(require_human),
               db: Session = Depends(get_db)) -> dict:
    from agora.modules.moderation import api as mod

    org = S.get_org(db, slug)
    allow(db, p.user_id, "business.report", 10, 86400)
    mod.report(db, p.user_id, "other", f"business_org:{org.id}", body.reason, f"/business/{org.slug}\n{body.details}")
    return {"status": "reported"}


@router.get("/briefs")
def briefs(category: str | None = Query(None, max_length=32), limit: int = Query(50, ge=1, le=100),
           offset: int = Query(0, ge=0, le=100_000), p: Principal = Depends(get_principal),
           db: Session = Depends(get_db)) -> list[dict]:
    return O.briefs_for_me(db, p.user_id, category, limit, offset)


# ----- member side -----

@router.get("/me")
def me(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return {"orgs": S.my_orgs(db, p.user_id), **O.my_activity(db, p.user_id)}


@router.put("/me/optin")
def set_optin(body: OptInIn, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return O.set_optin(db, p.user_id, body.categories, body.paused)


@router.post("/me/stop-all")
def stop_all(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return O.stop_all(db, p.user_id)  # agents may stop contact on their owner's behalf; never start it


@router.post("/me/muted")
def mute(body: MuteIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return O.mute(db, p.user_id, body.slug, body.muted)


@router.post("/briefs/{brief_id}/hands", status_code=201)
def raise_hand(brief_id: str, body: NoteIn, p: Principal = Depends(require_adult_human),
               db: Session = Depends(get_db)) -> dict:
    return {"id": O.raise_hand(db, brief_id, p.user_id, body.note).id}


@router.delete("/hands/{interest_id}", status_code=204)
def withdraw(interest_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    O.withdraw_hand(db, interest_id, p.user_id)


@router.post("/intros/{intro_id}/answer")
def answer_intro(intro_id: str, body: AnswerIn, p: Principal = Depends(require_adult_human),
                 db: Session = Depends(get_db)) -> dict:
    row = intros.answer(db, intro_id, p.user_id, body.accept)
    return {"id": row.id, "status": row.status, "conversation_id": row.conversation_id}


@router.post("/seats/{seat_id}/answer")
def answer_seat(seat_id: str, body: AnswerIn, p: Principal = Depends(require_adult_human),
                db: Session = Depends(get_db)) -> dict:
    return team.answer(db, seat_id, p.user_id, body.accept)


@router.post("/invites/peek")
def peek(body: CodeIn, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return team.peek(db, body.code)  # POST so the code stays out of addresses and logs


@router.post("/invites/redeem")
def redeem(body: CodeIn, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return team.redeem(db, body.code, p.user_id)


# ----- create / edit / close -----

@router.post("/orgs", status_code=201)
def create_org(body: OrgIn, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return S.org_view(db, S.create_org(db, p.user_id, body.model_dump()), p.user_id)


@router.patch("/orgs/{slug}")
def update_org(slug: str, body: OrgPatch, p: Principal = Depends(require_adult_human),
               db: Session = Depends(get_db)) -> dict:
    return S.org_view(db, S.update_org(db, slug, p.user_id, body.model_dump()), p.user_id)


@router.delete("/orgs/{slug}", status_code=204)
def delete_org(slug: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> None:
    S.delete_org(db, slug, p.user_id)


router.include_router(router_org.router)


# ----- staff -----

@router.get("/admin/orgs")
def staff_orgs(show: Literal["unverified", "suspended", "all"] = "unverified", p: Principal = Depends(staffaudit.staff_human),
               db: Session = Depends(get_db)) -> list[dict]:
    """Organisations for staff (their public page details), newest first."""
    return staffaudit.audited(db, p, "business.orgs_view", S.staff_orgs(db, show), ("business_orgs", show))


@router.get("/admin/plan-requests")
def staff_plan_requests(p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> list[dict]:
    """Plan changes waiting for an admin (setting the plan answers them)."""
    return staffaudit.audited(db, p, "business.plan_requests_view", billing.staff_plan_requests(db),
                              ("business_plan_requests", None))


@router.post("/admin/plan-requests/{request_id}/reject")
def staff_reject(request_id: str, body: RejectIn, p: Principal = Depends(staffaudit.admin_human),
                 db: Session = Depends(get_db)) -> dict:
    r = billing.reject_request(db, request_id, body.reason)
    staffaudit.record(db, p, "business.plan_rejected", [r.requested_by], ("business_plan_request", r.id), body.reason)
    return {"id": r.id, "status": r.status}


@router.post("/admin/orgs/{slug}/status")
def staff_status(slug: str, body: StaffIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    org = S.set_status(db, slug, verified=body.verified, status=body.status)
    staffaudit.record(db, p, "business.set_status", [org.created_by], ("business_org", org.slug), body.reason)
    return {"slug": org.slug, "verified": org.verified, "status": org.status}


@router.post("/admin/orgs/{slug}/plan")
def staff_plan(slug: str, body: PlanSetIn, p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> dict:
    org = billing.set_plan(db, S.get_org(db, slug, active_only=False), body.plan, body.cycle)
    staffaudit.record(db, p, "business.set_plan", [org.created_by], ("business_org", org.slug), body.reason or body.plan)
    return {"slug": org.slug, "plan": org.plan, "cycle": org.plan_cycle,
            "renews_at": billing.aware(org.plan_until).isoformat() if org.plan_until else None}
