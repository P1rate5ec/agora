"""Routes for seat holders (/v1/business/orgs/...). No route lists or searches members."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import CODE, ID, TEXT

from . import billing, briefs, intros, team
from . import outreach as O
from . import service as S
from .models import BusinessBrief

router = APIRouter()


class SeatIn(BaseModel):
    user_id: str = Field(max_length=ID)
    role: str = Field("member", max_length=CODE)


class RoleIn(BaseModel):
    role: str = Field(max_length=CODE)


class TransferIn(BaseModel):
    seat_id: str = Field(max_length=ID)


class BriefIn(BaseModel):
    category: str = Field(max_length=CODE)
    title: str = Field(min_length=4, max_length=160)
    body: str = Field(min_length=20, max_length=6000)
    fields: list[str] = Field(default_factory=list, max_length=12)
    compensation: str = Field(default="", max_length=200)
    remote: bool = True


class BriefPatch(BaseModel):
    category: str | None = Field(default=None, max_length=CODE)
    title: str | None = Field(default=None, min_length=4, max_length=160)
    body: str | None = Field(default=None, min_length=20, max_length=6000)
    fields: list[str] | None = Field(default=None, max_length=12)
    compensation: str | None = Field(default=None, max_length=200)
    remote: bool | None = None


class AnswerIn(BaseModel):
    accept: bool


class IntroIn(BaseModel):
    user_id: str | None = Field(default=None, max_length=ID)
    hand_id: str | None = Field(default=None, max_length=ID)
    category: str = Field(max_length=CODE)
    message: str = Field(min_length=20, max_length=2000)


class PlanReqIn(BaseModel):
    plan: str = Field(max_length=CODE)
    cycle: str = Field("monthly", max_length=TEXT)


def _brief(db: Session, brief_id: str, user_id: str, admin: bool = False) -> BusinessBrief:
    """404 for anyone outside the team, so brief ids reveal nothing."""
    b = db.get(BusinessBrief, brief_id)
    seat = S.seat_of(db, b.org_id, user_id) if b else None
    if b is None or seat is None:
        raise NotFound("brief not found")
    if admin:
        S.require_seat(db, b.org_id, user_id, admin=True)
    return b


# ----- team -----

@router.get("/orgs/{slug}/seats")
def seats(slug: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return team.seats(db, slug, p.user_id)


@router.post("/orgs/{slug}/seats", status_code=201)
def invite(slug: str, body: SeatIn, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    s = team.invite(db, slug, p.user_id, body.user_id, body.role)
    return {"seat_id": s.id, "role": s.role, "accepted": s.accepted}


@router.post("/orgs/{slug}/invite-links", status_code=201)
def invite_link(slug: str, body: RoleIn, p: Principal = Depends(require_adult_human),
                db: Session = Depends(get_db)) -> dict:
    s, code = team.invite_link(db, slug, p.user_id, body.role)
    return {"seat_id": s.id, "role": s.role, "code": code, "expires_days": team.INVITE_DAYS}


@router.patch("/orgs/{slug}/seats/{seat_id}")
def set_role(slug: str, seat_id: str, body: RoleIn, p: Principal = Depends(require_adult_human),
             db: Session = Depends(get_db)) -> dict:
    s = team.set_role(db, slug, p.user_id, seat_id, body.role)
    return {"seat_id": s.id, "role": s.role}


@router.delete("/orgs/{slug}/seats/{seat_id}", status_code=204)
def remove_seat(slug: str, seat_id: str, p: Principal = Depends(require_adult_human),
                db: Session = Depends(get_db)) -> None:
    team.remove(db, slug, p.user_id, seat_id)


@router.post("/orgs/{slug}/transfer")
def transfer(slug: str, body: TransferIn, p: Principal = Depends(require_adult_human),
             db: Session = Depends(get_db)) -> dict:
    team.transfer(db, slug, p.user_id, body.seat_id)
    return {"ok": True}


# ----- briefs -----

@router.get("/orgs/{slug}/briefs")
def org_briefs(slug: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return briefs.org_briefs(db, S.seat_org(db, slug, p.user_id, active=False), p.user_id)


@router.post("/orgs/{slug}/briefs", status_code=201)
def create_brief(slug: str, body: BriefIn, p: Principal = Depends(require_adult_human),
                 db: Session = Depends(get_db)) -> dict:
    org = S.seat_org(db, slug, p.user_id)
    return briefs.brief_view(briefs.create(db, org, p.user_id, body.model_dump()))


@router.patch("/briefs/{brief_id}")
def edit_brief(brief_id: str, body: BriefPatch, p: Principal = Depends(require_adult_human),
               db: Session = Depends(get_db)) -> dict:
    b = _brief(db, brief_id, p.user_id)
    S.get_org(db, b.org_id)
    return briefs.brief_view(briefs.edit(db, b, body.model_dump()))


@router.post("/briefs/{brief_id}/close")
def close_brief(brief_id: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return briefs.brief_view(briefs.close(db, _brief(db, brief_id, p.user_id)))


@router.post("/briefs/{brief_id}/reopen")
def reopen_brief(brief_id: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    b = _brief(db, brief_id, p.user_id)
    return briefs.brief_view(briefs.reopen(db, S.get_org(db, b.org_id), b))


@router.delete("/briefs/{brief_id}", status_code=204)
def delete_brief(brief_id: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> None:
    briefs.remove(db, _brief(db, brief_id, p.user_id, admin=True))


# ----- hands and intros -----

@router.get("/orgs/{slug}/hands")
def hands(slug: str, brief_id: str | None = None, p: Principal = Depends(get_principal),
          db: Session = Depends(get_db)) -> list[dict]:
    return O.hands_for_org(db, slug, p.user_id, brief_id)


@router.post("/hands/{interest_id}/answer")
def answer_hand(interest_id: str, body: AnswerIn, p: Principal = Depends(require_adult_human),
                db: Session = Depends(get_db)) -> dict:
    row = O.answer_hand(db, interest_id, p.user_id, body.accept)
    return {"id": row.id, "status": row.status, "conversation_id": row.conversation_id}


@router.get("/orgs/{slug}/intros")
def sent_intros(slug: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return intros.sent(db, slug, p.user_id)


@router.post("/orgs/{slug}/intros", status_code=201, response_model=None)
def send_intro(slug: str, body: IntroIn, p: Principal = Depends(require_adult_human),
               db: Session = Depends(get_db)) -> dict | JSONResponse:
    row = intros.send(db, slug, p.user_id, body.category, body.message, body.user_id, body.hand_id)
    if row is None:  # returned, not raised, so the attempt is committed and counted
        return JSONResponse({"detail": intros.NOT_AVAILABLE}, status_code=403)
    return {"id": row.id, "status": "pending"}


# ----- plan and usage -----

@router.get("/orgs/{slug}/usage")
def usage(slug: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    org = S.seat_org(db, slug, p.user_id, active=False)
    plan = billing.limits(org)
    return {"plan": billing.effective_plan(org), "label": plan["label"], "intros_used": intros.used(db, org.id),
            "intros_quota": plan["contacts_per_month"], "open_briefs": briefs.open_count(db, org.id),
            "open_briefs_quota": plan["open_briefs"], "seats_quota": plan["seats"], "cycle": org.plan_cycle,
            "renews_at": billing.aware(org.plan_until).isoformat() if org.plan_until else None,
            "pending_request": billing.pending_request(db, org.id)}


@router.post("/orgs/{slug}/plan-requests", status_code=201)
def request_plan(slug: str, body: PlanReqIn, p: Principal = Depends(require_adult_human),
                 db: Session = Depends(get_db)) -> dict:
    org = S.seat_org(db, slug, p.user_id, admin=True)
    r = billing.request_plan(db, org, p.user_id, body.plan, body.cycle)
    return {"id": r.id, "status": r.status, "note": "Staff confirm plan changes after billing is set up."}


@router.delete("/orgs/{slug}/plan-requests", status_code=204)
def cancel_plan_request(slug: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> None:
    billing.cancel_request(db, S.seat_org(db, slug, p.user_id, admin=True))
