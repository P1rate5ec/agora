"""Routes under /v1/coopmodel. Changes need an adult human (`require_adult_human`: a co-op is an agreement between
groups); lists take `limit` and `offset`."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import CODE, ID

from . import access, data, exits, rounds, views, votes
from . import service as svc
from .models import (
    CMContribution,
    CMCoop,
    CMDecision,
    CMLicense,
    CMModelVersion,
    CMPurge,
    CMRound,
    CMStatement,
)


def _flag() -> None:
    if not votes.flag_on():
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(prefix="/coopmodel", tags=["coopmodel"], dependencies=[Depends(_flag)])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Adult = Annotated[Principal, Depends(require_adult_human)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


class CoopIn(BaseModel):
    group_id: str = Field(max_length=ID)
    name: str = Field(max_length=200)
    purpose: str = Field(default="", max_length=2000)
    base_model: str = Field(default="", max_length=200)
    rulebook: dict[str, Any] | None = None
    training_location: dict[str, Any] | None = None


class GroupIn(BaseModel):
    group_id: str = Field(max_length=ID)


class ApplyIn(GroupIn):
    rulebook_version: int | None = None


class PersonIn(BaseModel):
    user_id: str = Field(max_length=ID)


class RepresentativeIn(GroupIn, PersonIn):
    pass


class ProposalIn(BaseModel):
    action: str = Field(max_length=CODE)
    payload: dict[str, Any] = Field(default_factory=dict)
    title: str = Field(default="", max_length=300)


class ContribIn(BaseModel):
    group_id: str = Field(max_length=ID)
    name: str = Field(max_length=200)
    descriptor: dict[str, Any] = Field(default_factory=dict)
    sha256: str = Field(max_length=64)
    weight: StrictInt = Field(default=1, ge=1, le=data.MAX_UNITS)


class CheckIn(BaseModel):
    accept: bool
    note: str = Field(default="", max_length=500)


class CompleteIn(BaseModel):
    model_sha256: str = Field(max_length=64)
    note: str = Field(default="", max_length=2000)


class ShaIn(BaseModel):
    model_sha256: str = Field(max_length=64)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class PreviewIn(BaseModel):
    amount_minor: StrictInt = Field(ge=0, le=svc.MAX_AMOUNT)
    version_id: str = Field(max_length=ID)


def _open(db: Session, coop_id: str, uid: str) -> CMCoop:
    coop = access.get_coop(db, coop_id)
    access.require_view(db, coop, uid)
    return coop


# ---- co-ops
@router.post("/coops", status_code=201)
def create(body: CoopIn, p: Adult, db: DB) -> dict:
    coop = svc.create_coop(db, p.user_id, body.group_id, body.name, body.purpose, body.base_model, body.rulebook,
                           body.training_location)
    return views.coop_view(db, coop, p.user_id)


@router.get("/coops/mine")
def mine(p: Me, db: DB, limit: Limit = 100, offset: Offset = 0) -> list[dict]:
    return views.mine(db, p.user_id, limit, offset)


@router.get("/coops/{coop_id}")
def get_coop(coop_id: str, p: Me, db: DB) -> dict:
    """Also brings the co-op up to date first (notice that ran out, a closed group, an empty seat)."""
    _open(db, coop_id, p.user_id)
    exits.settle(db, access.lock_coop(db, coop_id))
    return views.coop_view(db, _open(db, coop_id, p.user_id), p.user_id)


@router.post("/coops/{coop_id}/leave")
def leave(coop_id: str, body: GroupIn, p: Adult, db: DB) -> dict:
    return exits.leave(db, p.user_id, coop_id, body.group_id)


@router.post("/coops/{coop_id}/stay")
def stay(coop_id: str, body: GroupIn, p: Adult, db: DB) -> dict:
    exits.stay(db, p.user_id, coop_id, body.group_id)
    return {"group_id": body.group_id, "leaving_at": None}


@router.post("/coops/{coop_id}/representative")
def representative(coop_id: str, body: RepresentativeIn, p: Adult, db: DB) -> dict:
    m = exits.set_representative(db, p.user_id, coop_id, body.group_id, body.user_id)
    return {"group_id": m.group_id, "user_id": m.rep_user_id}


@router.get("/shares/mine")
def shares_mine(p: Me, db: DB) -> list[dict]:
    """What a group that left still holds: its share of released versions and its line of every split."""
    return views.former_shares(db, p.user_id)


# ---- invitations and applications
@router.post("/coops/{coop_id}/invites", status_code=201)
def invite(coop_id: str, body: PersonIn, p: Adult, db: DB) -> dict:
    i = svc.invite(db, p.user_id, coop_id, body.user_id)
    return {"id": i.id, "user_id": i.user_id, "status": i.status}


@router.get("/coops/{coop_id}/invites")
def coop_invites(coop_id: str, p: Me, db: DB) -> list[dict]:
    return views.coop_invites(db, _open(db, coop_id, p.user_id))


@router.get("/invites/mine")
def my_invites(p: Me, db: DB) -> list[dict]:
    return views.my_invites(db, p.user_id)


@router.post("/invites/{invite_id}/end")
def end_invite(invite_id: str, p: Adult, db: DB) -> dict:
    """Declines an invitation you received, or takes back one of your co-op."""
    return {"id": invite_id, "status": svc.end_invite(db, p.user_id, invite_id).status}


@router.post("/coops/{coop_id}/applications", status_code=201)
def apply(coop_id: str, body: ApplyIn, p: Adult, db: DB) -> dict:
    m = svc.apply(db, p.user_id, coop_id, body.group_id, body.rulebook_version)
    return {"member_id": m.id, "status": m.status}


@router.get("/coops/{coop_id}/applications")
def applications(coop_id: str, p: Me, db: DB) -> list[dict]:
    return views.applications(db, _open(db, coop_id, p.user_id))


@router.get("/applications/mine")
def my_applications(p: Me, db: DB) -> list[dict]:
    return views.my_applications(db, p.user_id)


@router.post("/applications/{member_id}/withdraw")
def withdraw_application(member_id: str, p: Adult, db: DB) -> dict:
    return {"member_id": member_id, "status": svc.withdraw_application(db, p.user_id, member_id).status}


# ---- votes
@router.post("/coops/{coop_id}/proposals", status_code=201)
def propose(coop_id: str, body: ProposalIn, p: Adult, db: DB) -> dict:
    """Opens a governance vote in the council group; vote with POST /v1/governance/proposals/{id}/vote as usual."""
    return svc.propose(db, p.user_id, coop_id, body.action, body.payload, body.title)


@router.get("/coops/{coop_id}/decisions")
def decisions(coop_id: str, p: Me, db: DB, limit: Limit = 100, offset: Offset = 0) -> list[dict]:
    from agora.modules.governance import api as gov

    _open(db, coop_id, p.user_id)
    gov.close_due_votes(db)
    coop = _open(db, coop_id, p.user_id)
    return votes.views(db, views.page(db, CMDecision, coop.id, limit, offset, newest=True), p.user_id)


@router.post("/coops/{coop_id}/decisions/{decision_id}/withdraw")
def withdraw_vote(coop_id: str, decision_id: str, p: Adult, db: DB) -> dict:
    _open(db, coop_id, p.user_id)
    coop = access.lock_coop(db, coop_id)
    d = votes.withdraw(db, coop, access.require_rep(db, coop, p.user_id), decision_id)
    return {"id": d.id, "status": d.status}


# ---- data
@router.post("/coops/{coop_id}/contributions", status_code=201)
def contribute(coop_id: str, body: ContribIn, p: Adult, db: DB) -> dict:
    return views.contribution_view(data.add_contribution(db, p.user_id, coop_id, body.group_id, body.name, body.descriptor,
                                                         body.sha256, body.weight))


@router.get("/coops/{coop_id}/contributions")
def contributions(coop_id: str, p: Me, db: DB, limit: Limit = 200, offset: Offset = 0) -> list[dict]:
    coop = _open(db, coop_id, p.user_id)
    return [views.contribution_view(c) for c in views.page(db, CMContribution, coop.id, limit, offset)]


@router.post("/contributions/{contribution_id}/check")
def check(contribution_id: str, body: CheckIn, p: Adult, db: DB) -> dict:
    return views.contribution_view(data.check_contribution(db, p.user_id, contribution_id, body.accept, body.note))


@router.post("/contributions/{contribution_id}/withdraw")
def withdraw(contribution_id: str, p: Adult, db: DB) -> dict:
    return {"id": contribution_id, "status": data.withdraw_contribution(db, p.user_id, contribution_id).status}


@router.get("/coops/{coop_id}/purges")
def purges(coop_id: str, p: Me, db: DB) -> list[dict]:
    coop = _open(db, coop_id, p.user_id)
    rows = views.page(db, CMPurge, coop.id, 200, 0, newest=True)
    names = access.group_names(db, {r.group_id for r in rows})
    return [views.purge_view(r, names) for r in rows]


@router.post("/purges/{purge_id}/confirm")
def confirm_purge(purge_id: str, p: Adult, db: DB) -> dict:
    r = exits.confirm_purge(db, p.user_id, purge_id)
    return views.purge_view(r, access.group_names(db, {r.group_id}))


# ---- rounds and models
@router.get("/coops/{coop_id}/locations")
def locations(coop_id: str, p: Me, db: DB) -> list[dict]:
    """Where this person could propose to train right now, with the reason when a place cannot be used."""
    coop = _open(db, coop_id, p.user_id)
    seat = access.seats(db, coop, p.user_id)
    rep = next((s for s in seat if s.is_rep), seat[0])
    return rounds.options(db, coop, rep.member.group_id, p.user_id)


@router.get("/coops/{coop_id}/rounds")
def list_rounds(coop_id: str, p: Me, db: DB, limit: Limit = 100, offset: Offset = 0) -> list[dict]:
    return views.round_page(db, _open(db, coop_id, p.user_id).id, limit, offset)


def _outcome(r: CMRound, v: CMModelVersion | None) -> dict:
    return {"round": rounds.round_views([r])[0], "version": views.version_view(v) if v else None}


@router.post("/rounds/{round_id}/complete", status_code=201)
def complete(round_id: str, body: CompleteIn, p: Adult, db: DB) -> dict:
    """`version` is null while another group still has to check the file."""
    return _outcome(*rounds.report(db, p.user_id, round_id, body.model_sha256, body.note))


@router.post("/rounds/{round_id}/confirm")
def confirm(round_id: str, body: ShaIn, p: Adult, db: DB) -> dict:
    v = rounds.confirm(db, p.user_id, round_id, body.model_sha256)
    r = db.execute(select(CMRound).where(CMRound.id == round_id)).scalar_one()
    return _outcome(r, v)


@router.post("/rounds/{round_id}/reopen")
def reopen(round_id: str, body: ReasonIn, p: Adult, db: DB) -> dict:
    return _outcome(rounds.reopen(db, p.user_id, round_id, body.reason), None)


@router.post("/rounds/{round_id}/cancel")
def cancel(round_id: str, body: ReasonIn, p: Adult, db: DB) -> dict:
    return _outcome(rounds.cancel(db, p.user_id, round_id, body.reason), None)


@router.get("/coops/{coop_id}/versions")
def versions(coop_id: str, p: Me, db: DB, limit: Limit = 100, offset: Offset = 0) -> list[dict]:
    coop = _open(db, coop_id, p.user_id)
    return [views.version_view(v) for v in views.page(db, CMModelVersion, coop.id, limit, offset)]


@router.post("/versions/{version_id}/register")
def register(version_id: str, p: Adult, db: DB) -> dict:
    return views.version_view(svc.retry_register(db, p.user_id, version_id))


@router.get("/coops/{coop_id}/licenses")
def licenses(coop_id: str, p: Me, db: DB, limit: Limit = 100, offset: Offset = 0) -> list[dict]:
    coop = _open(db, coop_id, p.user_id)
    return [views.license_view(x) for x in views.page(db, CMLicense, coop.id, limit, offset)]


@router.post("/coops/{coop_id}/revenue/preview")
def preview(coop_id: str, body: PreviewIn, p: Me, db: DB) -> dict:
    coop = _open(db, coop_id, p.user_id)
    v = db.get(CMModelVersion, body.version_id)
    if v is None or v.coop_id != coop_id:
        raise NotFound("model version not found")
    reserve, lines = svc.split(coop, v, body.amount_minor)
    return {"reserve_minor": reserve, "lines": lines, "statement_only": True}


@router.get("/coops/{coop_id}/statements")
def statements(coop_id: str, p: Me, db: DB, limit: Limit = 100, offset: Offset = 0) -> list[dict]:
    coop = _open(db, coop_id, p.user_id)
    return [views.statement_view(s) for s in views.page(db, CMStatement, coop.id, limit, offset)]
