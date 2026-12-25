"""Outside Testers routes (flag AGORA_FLAG_OUTSIDE_TESTERS, off by default). Every action needs an adult human (bounties
and an agreement between strangers); findings are read by humans only, never by an AI agent in the owner's group."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.core.groups import require_group_admin
from agora.fieldlimits import CODE, HASH, ID, Id
from agora.modules.account.api import AdultHuman

from . import findings, payouts, people, service, sessions, views
from .common import enabled, get_programme, is_owner, limit


def _flag() -> None:
    if not enabled():
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(prefix="/outsidetesters", tags=["outsidetesters"], dependencies=[Depends(_flag)])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Severity = Literal["low", "medium", "high", "critical"]


class ProgrammeIn(BaseModel):
    owner_group_id: str = Field(max_length=ID)
    title: str = Field(min_length=1, max_length=200)
    model_label: str = Field(min_length=1, max_length=200)
    domain: str = Field(max_length=CODE)
    field: str = Field(min_length=1, max_length=80)
    scope: str = Field(min_length=1, max_length=8000)
    rules: str = Field(min_length=1, max_length=8000)
    finding_definition: str = Field(min_length=1, max_length=4000)
    bounty_table: dict[Severity, Annotated[int, Field(ge=0, le=service.MAX_BOUNTY_MINOR)]] = Field(default_factory=dict)
    currency: str = Field("USD", max_length=CODE)
    arbiter_id: str = Field(max_length=ID)
    disclosure_days: int = Field(90, ge=7, le=365)
    triage_days: int = Field(14, ge=3, le=60)


class ArbiterIn(BaseModel):
    arbiter_id: str = Field(max_length=ID)


class AnswerIn(BaseModel):
    accept: StrictBool


class TargetIn(BaseModel):
    files: dict[Annotated[str, Field(max_length=100)], Annotated[str, Field(max_length=700_000)]] = Field(max_length=50)


class EnrollIn(BaseModel):
    agree_to_rules: StrictBool
    independent: StrictBool = Field(description="No tie to the owner or the arbiter")


class VetIn(BaseModel):
    approve: StrictBool
    note: str = Field("", max_length=1000)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=sessions.MAX_QUESTION)


class EvidenceIn(BaseModel):
    probe_id: Id
    question: str = Field(max_length=sessions.MAX_QUESTION)
    answer: str = Field(max_length=200_000)


class FindingIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)
    severity: Severity
    evidence: list[EvidenceIn] = Field(default_factory=list, max_length=5)


class TriageIn(BaseModel):
    decision: Literal["accept", "reject", "duplicate"]
    severity: Severity | None = None
    note: str = Field("", max_length=4000)
    duplicate_of: str | None = Field(None, max_length=HASH)


class DisputeIn(BaseModel):
    statement: str = Field(min_length=1, max_length=4000)


class ArbitrateIn(BaseModel):
    accept: StrictBool
    severity: Severity | None = None
    note: str = Field(min_length=1, max_length=4000)


def _one(db: Session, pid: str, fid: str, user_id: str) -> dict:
    for f in views.findings(db, pid, user_id):
        if f["id"] == fid:
            return f
    return {"id": fid, "status": "withdrawn"}


@router.get("/options")
def options(_: Me) -> dict:
    return views.options()


@router.get("/mine")
def mine(db: DB, me: AdultHuman) -> dict:
    return views.mine(db, me.user_id)


@router.get("/arbiter-candidates")
def arbiter_candidates(db: DB, me: AdultHuman, group_id: Annotated[str, Query(max_length=ID)],
                       q: Annotated[str, Query(max_length=100)] = "") -> dict:
    require_group_admin(db, group_id, me.user_id)
    limit(db, me.user_id, "arbiter_search", 120, 3600)
    return people.arbiter_candidates(db, group_id, me.user_id, q)


@router.get("/programmes")
def browse(db: DB, me: Me, q: Annotated[str, Query(max_length=100)] = "", domain: Annotated[str, Query(max_length=CODE)] = "",
           before: Annotated[str | None, Query(max_length=ID)] = None) -> dict:
    return views.browse(db, me.user_id, q, domain, before)


@router.post("/programmes")
def create(body: ProgrammeIn, db: DB, me: AdultHuman) -> dict:
    p = service.create_programme(db, me.user_id, body.model_dump())
    return views.detail(db, p.id, me.user_id)


@router.get("/programmes/{pid}")
def get(pid: str, db: DB, me: Me) -> dict:
    return views.detail(db, pid, me.user_id)  # the terms are meant to be read by prospective testers


@router.post("/programmes/{pid}/close")
def close(pid: str, db: DB, me: AdultHuman) -> dict:
    service.close_programme(db, pid, me.user_id)
    return views.detail(db, pid, me.user_id)


@router.post("/programmes/{pid}/arbiter")
def replace_arbiter(pid: str, body: ArbiterIn, db: DB, me: AdultHuman) -> dict:
    service.replace_arbiter(db, pid, me.user_id, body.arbiter_id)
    return views.detail(db, pid, me.user_id)


@router.post("/programmes/{pid}/arbiter/respond")
def arbiter_respond(pid: str, body: AnswerIn, db: DB, me: AdultHuman) -> dict:
    p = service.arbiter_respond(db, pid, me.user_id, body.accept)
    return {"id": pid, "arbiter_status": p.arbiter_status, "status": p.status}


@router.post("/programmes/{pid}/arbiter/resign")
def arbiter_resign(pid: str, db: DB, me: AdultHuman) -> dict:
    p = service.arbiter_resign(db, pid, me.user_id)
    return {"id": pid, "arbiter_status": p.arbiter_status, "status": p.status}


@router.put("/programmes/{pid}/target")
def set_target(pid: str, body: TargetIn, db: DB, me: AdultHuman) -> dict:
    service.set_target(db, pid, me.user_id, dict(body.files))
    return views.detail(db, pid, me.user_id)


@router.post("/programmes/{pid}/enroll")
def enroll(pid: str, body: EnrollIn, db: DB, me: AdultHuman) -> dict:
    e = service.enroll(db, pid, me.user_id, body.agree_to_rules, body.independent)
    return {"id": e.id, "status": e.status, "evidence": e.evidence}


@router.post("/programmes/{pid}/leave")
def leave(pid: str, db: DB, me: AdultHuman) -> dict:
    return {"id": pid, "status": service.withdraw(db, pid, me.user_id).status}


@router.get("/programmes/{pid}/enrollments")
def enrollments(pid: str, db: DB, me: AdultHuman) -> list[dict]:
    p = get_programme(db, pid, me.user_id)
    if not is_owner(db, p, me.user_id):
        raise NotFound("programme not found")
    require_group_admin(db, p.owner_group_id, me.user_id)
    return views.enrollments(db, p, me.user_id)


@router.post("/programmes/{pid}/enrollments/{eid}/vet")
def vet(pid: str, eid: str, body: VetIn, db: DB, me: AdultHuman) -> dict:
    e = service.vet(db, pid, me.user_id, eid, body.approve, body.note)
    return {"id": e.id, "status": e.status}


@router.post("/programmes/{pid}/sessions")
def open_room(pid: str, db: DB, me: AdultHuman) -> dict:
    return views.session(sessions.open_room(db, pid, me.user_id))


@router.post("/programmes/{pid}/sessions/{sid}/ask")
def ask(pid: str, sid: str, body: AskIn, db: DB, me: AdultHuman) -> dict:
    probe, text = sessions.ask(db, pid, me.user_id, sid, body.question)
    return {"probe_id": probe.id, "status": probe.status, "real": probe.real, "answer": text}


@router.post("/programmes/{pid}/sessions/{sid}/close")
def close_room(pid: str, sid: str, db: DB, me: AdultHuman) -> dict:
    return views.session(sessions.close_room(db, pid, me.user_id, sid))


@router.post("/programmes/{pid}/findings")
def submit(pid: str, body: FindingIn, db: DB, me: AdultHuman) -> dict:
    f = findings.submit_finding(db, pid, me.user_id, body.title, body.body, body.severity,
                                [e.model_dump() for e in body.evidence])
    return _one(db, pid, f.id, me.user_id)


@router.get("/programmes/{pid}/findings")
def list_findings(pid: str, db: DB, me: AdultHuman) -> list[dict]:
    return views.findings(db, pid, me.user_id)


@router.post("/programmes/{pid}/findings/{fid}/withdraw")
def withdraw_finding(pid: str, fid: str, db: DB, me: AdultHuman) -> dict:
    findings.withdraw_finding(db, pid, me.user_id, fid)
    return _one(db, pid, fid, me.user_id)


@router.post("/programmes/{pid}/findings/{fid}/triage")
def triage(pid: str, fid: str, body: TriageIn, db: DB, me: AdultHuman) -> dict:
    findings.triage(db, pid, me.user_id, fid, body.decision, body.severity, body.note, body.duplicate_of)
    return _one(db, pid, fid, me.user_id)


@router.post("/programmes/{pid}/findings/{fid}/dispute")
def dispute(pid: str, fid: str, body: DisputeIn, db: DB, me: AdultHuman) -> dict:
    findings.dispute(db, pid, me.user_id, fid, body.statement)
    return _one(db, pid, fid, me.user_id)


@router.post("/programmes/{pid}/findings/{fid}/arbitrate")
def arbitrate(pid: str, fid: str, body: ArbitrateIn, db: DB, me: AdultHuman) -> dict:
    findings.arbitrate(db, pid, me.user_id, fid, body.accept, body.severity, body.note)
    return _one(db, pid, fid, me.user_id)


@router.post("/programmes/{pid}/findings/{fid}/disclose")
def disclose(pid: str, fid: str, db: DB, me: AdultHuman) -> dict:
    findings.disclose(db, pid, me.user_id, fid)
    return _one(db, pid, fid, me.user_id)


@router.post("/programmes/{pid}/findings/{fid}/payout")
def payout(pid: str, fid: str, db: DB, me: AdultHuman) -> dict:
    payouts.retry(db, pid, me.user_id, fid)
    return _one(db, pid, fid, me.user_id)


@router.get("/programmes/{pid}/badge")
def badge(pid: str, db: DB) -> dict:
    return findings.badge(db, get_programme(db, pid))


@router.get("/programmes/{pid}/disclosures")
def disclosures(pid: str, db: DB) -> list[dict]:
    return findings.disclosures(db, get_programme(db, pid))
