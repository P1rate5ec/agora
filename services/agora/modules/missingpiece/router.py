from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, ID, Code, Id
from agora.modules.staffaudit import api as staffaudit

from . import asks, contact, followup
from . import opportunity as opp
from . import replicate as rep
from . import service as svc

router = APIRouter(prefix="/missingpiece", tags=["missingpiece"])
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=10_000)]
Hex = Annotated[str, Field(max_length=100)]
Skill = Annotated[str, Field(max_length=100)]


class CreateIn(BaseModel):
    title: str = Field(max_length=300)
    description: str = Field(default="", max_length=5000)
    skills: list[Skill] = Field(default_factory=list, max_length=20)
    field: str = Field(default="", max_length=200)
    offers: list[Code] = Field(default_factory=list, max_length=10)
    visibility: str = Field("targeted", max_length=CODE)
    group_id: str | None = Field(None, max_length=ID)


class RespondIn(BaseModel):
    response: str = Field(max_length=CODE)
    note: str = Field(default="", max_length=2000)


class ReferIn(BaseModel):
    user_id: str = Field(max_length=ID)


class CloseIn(BaseModel):
    helper_id: str | None = Field(None, max_length=ID)
    outcome: str | None = Field(None, max_length=CODE)
    note: str = Field(default="", max_length=2000)


class ConnectIn(BaseModel):
    note: str = Field(default="", max_length=svc.NOTE_MAX)


class InviteIn(BaseModel):
    group_id: str = Field(max_length=ID)


class SettingsIn(BaseModel):
    pings_enabled: bool


@router.post("/requests", status_code=201)
def create(body: CreateIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    req = svc.create_request(db, p.user_id, **body.model_dump())
    return svc.mine_views(db, [req], p.user_id)[0]


@router.get("/requests/mine")
def mine(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
         limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return svc.list_mine(db, p.user_id, limit, offset)


@router.get("/board")
def board(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
          limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return svc.board(db, p.user_id, limit, offset)


@router.get("/inbox")
def inbox(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
          limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return svc.inbox(db, p.user_id, limit, offset)


@router.get("/settings")
def get_settings(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return svc.settings_view(db, p.user_id)


@router.put("/settings")
def put_settings(body: SettingsIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    contact.set_pings_enabled(db, p.user_id, body.pings_enabled)
    return svc.settings_view(db, p.user_id)


@router.get("/requests/{request_id}")
def detail(request_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return svc.get_visible(db, request_id, p.user_id)


@router.post("/requests/{request_id}/respond")
def respond(request_id: str, body: RespondIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    ping = svc.respond(db, request_id, p.user_id, body.response, body.note)
    return {"status": ping.status}


@router.post("/requests/{request_id}/refer", status_code=201)
def refer(request_id: str, body: ReferIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    contact.spend(db, p.user_id, "refer_try", svc.REFER_TRIES_PER_DAY, "suggestions")
    svc.refer(db, request_id, p.user_id, body.user_id)
    return {"referred": body.user_id}


@router.get("/requests/{request_id}/helpers")
def helpers(request_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return svc.helpers(db, request_id, p.user_id)


@router.get("/requests/{request_id}/helpers/{helper_id}/connect")
def connect(request_id: str, helper_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return svc.connect_data(db, request_id, p.user_id, helper_id)


@router.post("/requests/{request_id}/helpers/{helper_id}/connect", status_code=201)
def send_connect(request_id: str, helper_id: str, body: ConnectIn, p: Principal = Depends(require_member_human),
                 db: Session = Depends(get_db)) -> dict:
    return svc.connect(db, request_id, p.user_id, helper_id, body.note)


@router.post("/requests/{request_id}/helpers/{helper_id}/invite")
def invite(request_id: str, helper_id: str, body: InviteIn, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    return svc.invite_to_group(db, request_id, p.user_id, helper_id, body.group_id)


@router.post("/requests/{request_id}/close")
def close(request_id: str, body: CloseIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    req = svc.close_request(db, request_id, p.user_id, body.helper_id, body.note, body.outcome)
    return svc.mine_views(db, [req], p.user_id)[0]


@router.get("/metrics")
def metrics(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    """Staff: counts only, no ids and no text."""
    return followup.metrics(db)


# ---- opportunities -------------------------------------------------------------------------

class OppIn(BaseModel):
    kind: str = Field(max_length=CODE)
    title: str = Field(max_length=300)
    description: str = Field(default="", max_length=5000)
    fields: list[Skill] = Field(default_factory=list, max_length=20)
    deadline: date | None = None
    url: str = Field(default="", max_length=1000)


class TeamIn(BaseModel):
    user_ids: list[Id] = Field(max_length=20)
    name: str = Field(default="", max_length=200)
    group_id: Id | None = None  # the team I already made for this; else a new group


class AnswerIn(BaseModel):
    accept: bool


class InterestIn(BaseModel):
    interested: bool


@router.post("/opportunities", status_code=201)
def opp_create(body: OppIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return opp.view(opp.create(db, p.user_id, **body.model_dump()))


@router.get("/opportunities")
def opp_list(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
             limit: Limit = 20, offset: Offset = 0) -> list[dict]:
    return opp.for_user(db, p.user_id, limit, offset)


@router.get("/opportunities/mine")
def opp_mine(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
             limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return opp.mine(db, p.user_id, limit, offset)


@router.post("/opportunities/{opp_id}/close")
def opp_close(opp_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return opp.view(opp.close(db, opp_id, p.user_id))


@router.get("/teams")
def opp_teams(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return opp.my_teams(db, p.user_id)


@router.get("/team-invites")
def opp_invites(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return opp.my_invites(db, p.user_id)


@router.post("/team-invites/{invite_id}/answer")
def opp_answer(invite_id: str, body: AnswerIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return opp.answer_invite(db, invite_id, p.user_id, body.accept)


@router.get("/team-asks")
def team_asks(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
              limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    """People looking for a team who asked me, privately, whether I am interested."""
    return asks.received(db, p.user_id, limit, offset)


@router.get("/team-asks/sent")
def team_asks_sent(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return asks.sent(db, p.user_id)


@router.post("/team-asks/{ask_id}/answer")
def team_ask_answer(ask_id: str, body: InterestIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return asks.answer(db, ask_id, p.user_id, body.interested)


@router.get("/opportunities/{opp_id}/ask")
def opp_ask_status(opp_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return asks.status(db, opp_id, p.user_id)


@router.post("/opportunities/{opp_id}/ask")
def opp_ask(opp_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """Ask people who fit, in private: how many were asked, and who said yes."""
    return asks.ask(db, opp_id, p.user_id)


@router.get("/opportunities/{opp_id}/matches")
def opp_matches(opp_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return opp.matches(db, opp_id, p.user_id)


@router.post("/opportunities/{opp_id}/team", status_code=201)
def opp_team(opp_id: str, body: TeamIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    contact.spend(db, p.user_id, "team_try", opp.TEAM_TRIES_PER_DAY, "new teams")
    return opp.form_team(db, opp_id, p.user_id, body.user_ids, body.name, body.group_id)


# ---- replication ---------------------------------------------------------------------------

class ChallengeIn(BaseModel):
    subject_kind: str = Field(max_length=CODE)
    subject_id: str = Field(max_length=128)
    title: str = Field(max_length=300)
    description: str = Field(default="", max_length=5000)
    code_url: str = Field(default="", max_length=1000)
    data_url: str = Field(default="", max_length=1000)
    required_agreeing: int = Field(rep.MIN_AGREEING, ge=rep.MIN_AGREEING, le=10)


class ResultIn(BaseModel):
    outcome: str = Field(max_length=CODE)
    report: str = Field(default="", max_length=10000)
    artifact_hashes: list[Hex] = Field(default_factory=list, max_length=50)


class OwnerResponseIn(BaseModel):
    response: str = Field(min_length=1, max_length=5000)


@router.post("/replications", status_code=201)
def rep_open(body: ChallengeIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return rep.views(db, [rep.open_challenge(db, p.user_id, **body.model_dump())], p.user_id)[0]


@router.get("/replications")
def rep_list(p: Principal = Depends(get_principal), db: Session = Depends(get_db),
             mine: bool = False, limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return rep.list_open(db, p.user_id, mine, limit, offset)


@router.get("/replications/{cid}")
def rep_get(cid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return rep.detail(db, cid, p.user_id)


@router.post("/replications/{cid}/results", status_code=201)
def rep_submit(cid: str, body: ResultIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    r = rep.submit_result(db, cid, p.user_id, body.outcome, body.report, body.artifact_hashes)
    c = rep.get(db, cid, p.user_id)
    return {"id": r.id, "independent": r.independent, "badges": rep.subject_badges(db, c.subject_kind, c.subject_id)}


@router.post("/replications/results/{rid}/respond")
def rep_respond(rid: str, body: OwnerResponseIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    rep.respond_to_result(db, rid, p.user_id, body.response)
    return {"ok": True}


@router.post("/replications/{cid}/close")
def rep_close(cid: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return rep.views(db, [rep.close_challenge(db, cid, p.user_id)], p.user_id)[0]
