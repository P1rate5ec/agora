"""Routes for business and startup accounts (/v1/business). No route lists or searches members."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, ID, TEXT
from agora.modules.staffaudit import api as staffaudit

from . import outreach as O
from . import plans as P
from . import service as S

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


class SeatIn(BaseModel):
    user_id: str = Field(max_length=ID)
    role: str = Field("member", max_length=CODE)


class BriefIn(BaseModel):
    category: str = Field(max_length=CODE)
    title: str = Field(min_length=4, max_length=160)
    body: str = Field(min_length=20, max_length=6000)
    fields: list[str] = Field(default_factory=list, max_length=12)
    compensation: str = Field(default="", max_length=200)
    remote: bool = True


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


class AnswerIn(BaseModel):
    accept: bool


class OptInIn(BaseModel):
    categories: list[str] = Field(default_factory=list, max_length=6)
    paused: bool = False


class IntroIn(BaseModel):
    user_id: str = Field(max_length=ID)
    category: str = Field(max_length=CODE)
    message: str = Field(min_length=20, max_length=2000)


class PlanReqIn(BaseModel):
    plan: str = Field(max_length=CODE)
    cycle: str = Field("monthly", max_length=TEXT)


class StaffIn(BaseModel):
    verified: bool | None = None
    status: str | None = Field(None, max_length=CODE)
    reason: str = Field(default="", max_length=500)  # kept in the staff audit log


class PlanSetIn(BaseModel):
    plan: str = Field(max_length=CODE)
    reason: str = Field(default="", max_length=500)


# ----- public to signed-in members -----

@router.get("/plans")
def plans() -> dict:
    return {"plans": P.public_plans(), "categories": list(P.CATEGORIES), "stages": list(P.STAGES),
            "never_for_sale": list(P.NEVER_FOR_SALE), "annual_months_charged": P.ANNUAL_MONTHS_CHARGED,
            "members_pay": 0}


@router.get("/directory")
def directory(kind: str | None = None, field: str | None = None, looking_for: str | None = None, q: str | None = None,
              p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return S.directory(db, kind, field, looking_for, q)


@router.get("/orgs/{slug}")
def org(slug: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return S.org_view(db, S.get_org(db, slug), p.user_id)


@router.get("/briefs")
def briefs(category: str | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return O.briefs_for_me(db, p.user_id, category)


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


@router.post("/briefs/{brief_id}/hands", status_code=201)
def raise_hand(brief_id: str, body: NoteIn, p: Principal = Depends(require_adult_human),
               db: Session = Depends(get_db)) -> dict:
    return {"id": O.raise_hand(db, brief_id, p.user_id, body.note).id}


@router.delete("/hands/{interest_id}", status_code=204)
def withdraw(interest_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> None:
    O.withdraw_hand(db, interest_id, p.user_id)


@router.post("/intros/{intro_id}/answer")
def answer_intro(intro_id: str, body: AnswerIn, p: Principal = Depends(require_adult_human),
                 db: Session = Depends(get_db)) -> dict:
    row = O.answer_intro(db, intro_id, p.user_id, body.accept)
    return {"id": row.id, "status": row.status, "conversation_id": row.conversation_id}


@router.post("/seats/{seat_id}/answer")
def answer_seat(seat_id: str, body: AnswerIn, p: Principal = Depends(require_adult_human),
                db: Session = Depends(get_db)) -> dict:
    return S.answer_seat(db, seat_id, p.user_id, body.accept)


# ----- org side (seat holders) -----

@router.post("/orgs", status_code=201)
def create_org(body: OrgIn, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return S.org_view(db, S.create_org(db, p.user_id, body.model_dump()), p.user_id)


@router.patch("/orgs/{slug}")
def update_org(slug: str, body: OrgPatch, p: Principal = Depends(require_adult_human),
               db: Session = Depends(get_db)) -> dict:
    return S.org_view(db, S.update_org(db, slug, p.user_id, body.model_dump()), p.user_id)


@router.post("/orgs/{slug}/seats", status_code=201)
def invite(slug: str, body: SeatIn, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    s = S.invite_seat(db, slug, p.user_id, body.user_id, body.role)
    return {"seat_id": s.id, "role": s.role, "accepted": s.accepted}


@router.post("/orgs/{slug}/briefs", status_code=201)
def create_brief(slug: str, body: BriefIn, p: Principal = Depends(require_adult_human),
                 db: Session = Depends(get_db)) -> dict:
    return S.brief_view(S.create_brief(db, slug, p.user_id, body.model_dump()))


@router.post("/briefs/{brief_id}/close")
def close_brief(brief_id: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return S.brief_view(S.close_brief(db, brief_id, p.user_id))


@router.get("/orgs/{slug}/hands")
def hands(slug: str, brief_id: str | None = None, p: Principal = Depends(get_principal),
          db: Session = Depends(get_db)) -> list[dict]:
    return O.interests_for_org(db, slug, p.user_id, brief_id)


@router.post("/hands/{interest_id}/answer")
def answer_hand(interest_id: str, body: AnswerIn, p: Principal = Depends(require_adult_human),
                db: Session = Depends(get_db)) -> dict:
    row = O.answer_interest(db, interest_id, p.user_id, body.accept)
    return {"id": row.id, "status": row.status, "conversation_id": row.conversation_id}


@router.post("/orgs/{slug}/intros", status_code=201)
def send_intro(slug: str, body: IntroIn, p: Principal = Depends(require_adult_human),
               db: Session = Depends(get_db)) -> dict:
    row = O.send_intro(db, slug, p.user_id, body.user_id, body.category, body.message)
    return {"id": row.id, "status": row.status}


@router.get("/orgs/{slug}/usage")
def usage(slug: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    org = S.get_org(db, slug)
    S.require_seat(db, org.id, p.user_id)
    plan = P.plan(org.plan)
    return {"plan": org.plan, "label": plan["label"], "intros_used": O.intros_used(db, org.id),
            "intros_quota": plan["contacts_per_month"], "open_briefs": len(S.open_briefs(db, org.id)),
            "open_briefs_quota": plan["open_briefs"], "seats_quota": plan["seats"]}


@router.post("/orgs/{slug}/plan-requests", status_code=201)
def request_plan(slug: str, body: PlanReqIn, p: Principal = Depends(require_adult_human),
                 db: Session = Depends(get_db)) -> dict:
    r = S.request_plan(db, slug, p.user_id, body.plan, body.cycle)
    return {"id": r.id, "status": r.status, "note": "Staff confirm plan changes after billing is set up."}


# ----- staff -----

@router.get("/admin/orgs")
def staff_orgs(show: Literal["unverified", "suspended", "all"] = "unverified", p: Principal = Depends(staffaudit.staff_human),
               db: Session = Depends(get_db)) -> list[dict]:
    """Organisations for staff (their public page details), newest first."""
    return staffaudit.audited(db, p, "business.orgs_view", S.staff_orgs(db, show), ("business_orgs", show))


@router.get("/admin/plan-requests")
def staff_plan_requests(p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> list[dict]:
    """Plan changes waiting for an admin (setting the plan answers them)."""
    return staffaudit.audited(db, p, "business.plan_requests_view", S.staff_plan_requests(db), ("business_plan_requests", None))


@router.post("/admin/orgs/{slug}/status")
def staff_status(slug: str, body: StaffIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    org = S.set_status(db, slug, verified=body.verified, status=body.status)
    staffaudit.record(db, p, "business.set_status", [org.created_by], ("business_org", org.slug), body.reason)
    return {"slug": org.slug, "verified": org.verified, "status": org.status}


@router.post("/admin/orgs/{slug}/plan")
def staff_plan(slug: str, body: PlanSetIn, p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> dict:
    org = S.set_plan(db, slug, body.plan)
    staffaudit.record(db, p, "business.set_plan", [org.created_by], ("business_org", org.slug), body.reason or body.plan)
    return {"slug": org.slug, "plan": org.plan}
