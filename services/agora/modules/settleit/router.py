from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human, require_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, HASH, ID
from agora.modules.staffaudit import api as staffaudit

from . import circle, negotiate, outcome, runner, view
from . import common as c
from .models import SIDispute

router = APIRouter(prefix="/settleit", tags=["settleit"])
# Every step of a disagreement is a human adult's act (agents never claim, sign, approve, run or publish).
Adult = Depends(require_adult_human)


class CreateIn(BaseModel):
    other_user_id: str = Field(max_length=ID)
    topic: str = Field(min_length=3, max_length=300)
    source_kind: str = Field("none", max_length=CODE)
    source_ref: str = Field(default="", max_length=200)


class ClaimIn(BaseModel):
    claim: str | None = Field(default=None, max_length=3000)
    would_change_mind: str | None = Field(default=None, max_length=3000)
    prediction: str | None = Field(default=None, max_length=3000)


class TestIn(BaseModel):
    protocol: str = Field(min_length=10, max_length=10000)
    success_criteria: dict[str, str] = Field(max_length=8)
    inconclusive_criteria: str = Field(min_length=3, max_length=3000)


class SignIn(BaseModel):
    version: int
    agreement: str | None = Field(default=None, max_length=HASH)  # from proposed_test: what was on the screen


class LabIn(BaseModel):
    lab_user_id: str = Field(max_length=ID)
    amount_minor: int | None = Field(default=None, ge=1)
    currency: str = Field("USD", max_length=CODE)
    from_circle: bool = False  # one of the proposer's own connections or group members; the other side is told


class ApproveIn(BaseModel):
    know_them: bool = False  # "I know this person too": needed when it is so; both sides then see it


class AnswerIn(BaseModel):
    accept: bool


class ResultIn(BaseModel):
    outcome: str = Field(max_length=CODE)
    observations: str = Field(default="", max_length=10000)
    data_sha256: str | None = Field(default=None, pattern='^[0-9a-fA-F]{64}$', max_length=HASH)
    evidence_url: str = Field(default="", max_length=500)


class VerdictIn(BaseModel):
    verdict: Literal["acknowledged", "contested"]
    reason: str = Field(default="", max_length=1000)


class RespIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ConsentIn(BaseModel):
    publish: bool


class ReportIn(BaseModel):
    details: str = Field(min_length=3, max_length=500)


class StaffIn(BaseModel):
    action: Literal["take_down", "keep"]
    reason: str = Field(default="", max_length=500)


def _get(db: Session, did: str, p: Principal) -> SIDispute:
    return c.load(db, did, p.user_id, lock=True)


def _out(db: Session, d: SIDispute, p: Principal, full: bool = False) -> dict[str, Any]:
    out = view.brief(db, d, p.user_id)
    if full:
        out["page"] = view.page(db, d, viewer=p.user_id)
    return out


@router.post("/disputes", status_code=201)
def create(body: CreateIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    d = negotiate.create(db, p.user_id, body.other_user_id, body.topic, body.source_kind, body.source_ref)
    return _out(db, d, p)


@router.get("/disputes")
def mine(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
         p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(SIDispute).where(or_(
        SIDispute.party_a_id == p.user_id, SIDispute.party_b_id == p.user_id,
        and_(SIDispute.lab_user_id == p.user_id, SIDispute.status.in_(c.RUNNER_VISIBLE))))
        .order_by(SIDispute.created_at.desc(), SIDispute.id).limit(limit).offset(offset)).scalars().all()
    for d in rows:
        c.expire(db, d)
    return [view.brief(db, d, p.user_id) for d in rows if c.can_see(d, p.user_id)]


@router.get("/disputes/{did}")
def get(did: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return _out(db, c.load(db, did, p.user_id), p, full=True)


@router.post("/disputes/{did}/respond")
def respond_invite(did: str, body: AnswerIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    return _out(db, negotiate.respond_invite(db, _get(db, did, p), p.user_id, body.accept), p)


@router.post("/disputes/{did}/withdraw")
def withdraw(did: str, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    return _out(db, negotiate.withdraw(db, _get(db, did, p), p.user_id), p)


@router.post("/disputes/{did}/keep-running")
def keep_running(did: str, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    return _out(db, negotiate.keep_running(db, _get(db, did, p), p.user_id), p)


@router.put("/disputes/{did}/claim")
def set_claim(did: str, body: ClaimIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    x = negotiate.set_claim(db, _get(db, did, p), p.user_id, body.model_dump(exclude_unset=True, exclude_none=True))
    return {"claim": x.claim, "would_change_mind": x.would_change_mind, "prediction": x.prediction}


@router.post("/disputes/{did}/tests", status_code=201)
def propose(did: str, body: TestIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    t = negotiate.propose_test(db, _get(db, did, p), p.user_id, body.protocol, body.success_criteria,
                               body.inconclusive_criteria)
    return {"version": t.version, "outcomes": t.success_criteria}


@router.post("/disputes/{did}/sign")
def sign(did: str, body: SignIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    return _out(db, negotiate.sign(db, _get(db, did, p), p.user_id, body.version, body.agreement), p)


@router.delete("/disputes/{did}/sign")
def unsign(did: str, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    return _out(db, negotiate.unsign(db, _get(db, did, p), p.user_id), p)


@router.get("/disputes/{did}/lab-candidates")
def candidates(did: str, q: str = Query("", max_length=200), p: Principal = Adult,
               db: Session = Depends(get_db)) -> list[dict]:
    d = c.load(db, did, p.user_id)
    c.require_party(d, p.user_id)
    return runner.candidates(db, d, p.user_id, q)


@router.get("/disputes/{did}/lab-circle")
def lab_circle(did: str, q: str = Query("", max_length=200), p: Principal = Adult,
               db: Session = Depends(get_db)) -> list[dict]:
    """People the caller can offer as the runner: their own connections and members of their groups."""
    d = c.load(db, did, p.user_id)
    c.require_party(d, p.user_id)
    return circle.people(db, d, p.user_id, q)


@router.post("/disputes/{did}/lab")
def propose_lab(did: str, body: LabIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    fee = {"amount_minor": body.amount_minor, "currency": body.currency} if body.amount_minor else None
    return _out(db, runner.propose(db, _get(db, did, p), p.user_id, body.lab_user_id, fee, body.from_circle), p)


@router.post("/disputes/{did}/lab/approve")
def approve_lab(did: str, body: ApproveIn | None = None, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    return _out(db, runner.approve(db, _get(db, did, p), p.user_id, bool(body and body.know_them)), p)


@router.post("/disputes/{did}/lab/reject")
def reject_lab(did: str, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    return _out(db, runner.reject(db, _get(db, did, p), p.user_id), p)


@router.post("/disputes/{did}/lab/answer")
def lab_answer(did: str, body: AnswerIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    d = runner.answer(db, _get(db, did, p), p.user_id, body.accept)
    if not c.can_see(d, p.user_id):  # they declined: they no longer see it
        return {"id": d.id, "status": "declined_run"}
    return _out(db, d, p)


@router.post("/disputes/{did}/lab/step-down")
def step_down(did: str, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    runner.step_down(db, _get(db, did, p), p.user_id)
    return {"id": did, "status": "declined_run"}


@router.post("/disputes/{did}/result", status_code=201)
def result(did: str, body: ResultIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    r = outcome.submit(db, _get(db, did, p), p.user_id, body.outcome, body.observations, body.data_sha256,
                       body.evidence_url)
    return {"outcome": r.outcome, "sha256": r.sha256, "seal_id": r.seal_id}


@router.post("/disputes/{did}/result/answer")
def answer_result(did: str, body: VerdictIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    d = _get(db, did, p)
    outcome.answer(db, d, p.user_id, body.verdict, body.reason)
    return _out(db, d, p)


@router.post("/disputes/{did}/responses", status_code=201)
def respond(did: str, body: RespIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    outcome.respond(db, _get(db, did, p), p.user_id, body.text)
    return {"ok": True}


@router.put("/disputes/{did}/publish")
def publish(did: str, body: ConsentIn, p: Principal = Adult, db: Session = Depends(get_db)) -> dict:
    return _out(db, outcome.consent_publish(db, _get(db, did, p), p.user_id, body.publish), p)


@router.get("/public/{did}")
def public(did: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    out = view.page(db, outcome.published(db, did, p.user_id), public=True)
    out.pop("neutral_lab", None)
    return out


@router.post("/reports/{did}", status_code=201)
def report(did: str, body: ReportIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    outcome.report(db, did, p.user_id, body.details)
    return {"status": "reported"}


@router.get("/moderation/reported")
def reported(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> list[dict]:
    """Staff: published records that readers reported, with the words in them; never who reported."""
    return staffaudit.audited(db, p, "settleit.reported_view", outcome.reported(db), ("settleit_reported", None))


@router.post("/moderation/{did}")
def moderate(did: str, body: StaffIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    d = outcome.take_down(db, did) if body.action == "take_down" else outcome.keep_up(db, did)
    staffaudit.record(db, p, "settleit." + body.action, list(c.parties(d)), ("settleit", d.id), body.reason)
    return {"id": d.id, "published": bool(d.publish_consent)}
