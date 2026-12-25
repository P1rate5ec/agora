from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import ID
from agora.modules.account.api import require_member  # age check; agents count via their owner
from agora.modules.staffaudit import api as staffaudit

from . import access, meter, moderate, views
from . import service as svc
from .models import TickleProposal

router = APIRouter(prefix="/tickles", tags=["tickles"])
Human = Depends(require_member_human)


class TickleIn(BaseModel):
    group_id: str = Field(max_length=ID)
    title: str = Field(min_length=3, max_length=200)
    premise: str = Field(default="", max_length=5000)
    kind: Literal["hypothetical", "worldbuilding", "scifi_real"] = "hypothetical"
    visibility: Literal["public", "private"] = "private"


class TickleEdit(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=200)
    premise: str | None = Field(None, max_length=5000)
    visibility: Literal["public", "private"] | None = None
    archived: bool | None = None


class ProposalIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    parent_canon_id: str | None = Field(None, max_length=ID)
    branch_id: str | None = Field(None, max_length=ID)
    branch_name: str = Field("", max_length=80)
    replaces_canon_id: str | None = Field(None, max_length=ID)


class ProposalEdit(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class VoteIn(BaseModel):
    vote: Literal["yes", "no", "clear"]
    version: str | None = Field(None, max_length=64)  # the proposal's `version`: the words the voter read


class RealityIn(BaseModel):
    score: int = Field(ge=0, le=100)


class EvidenceIn(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    title: str = Field(min_length=3, max_length=200)
    note: str = Field("", max_length=1000)
    direction: Literal["toward", "against"]


class VerdictIn(BaseModel):
    verdict: Literal["holds", "weak"]


class ReportIn(BaseModel):
    target: Literal["tickle", "proposal", "canon", "evidence"]
    target_id: str = Field(max_length=ID)
    reason: str = Field("other", max_length=32)
    details: str = Field("", max_length=500)


class RemoveIn(BaseModel):
    target: Literal["tickle", "proposal", "canon", "evidence"]
    target_id: str = Field(max_length=ID)


class StaffIn(RemoveIn):
    reason: str = Field("", max_length=500)  # kept in the staff audit log


@router.post("", status_code=201)
def create_tickle(body: TickleIn, p: Principal = Depends(require_member), db: Session = Depends(get_db)) -> dict[str, Any]:
    t = svc.create_tickle(db, p.user_id, body.group_id, body.title, body.premise, body.kind, body.visibility)
    return views.tickle_view(db, t, p.user_id, full=True)


@router.get("")
def list_tickles(group_id: str | None = Query(None, max_length=ID), visibility: Literal["public", "private"] | None = None,
                 limit: int = Query(200, ge=1, le=200), offset: int = Query(0, ge=0),
                 p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = svc.list_tickles(db, p.user_id, group_id, visibility, limit, offset)
    return {"items": [views.tickle_view(db, t, p.user_id) for t in rows]}


@router.post("/proposals/{pid}/vote")
def vote(pid: str, body: VoteIn, p: Principal = Human, db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.proposal_view(db, svc.vote(db, pid, p.user_id, body.vote, body.version), user_id=p.user_id)


@router.put("/proposals/{pid}")
def edit_proposal(pid: str, body: ProposalEdit, p: Principal = Depends(require_member),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.proposal_view(db, svc.edit_proposal(db, pid, p.user_id, body.text), user_id=p.user_id)


@router.post("/proposals/{pid}/withdraw")
def withdraw_proposal(pid: str, p: Principal = Depends(require_member), db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.proposal_view(db, svc.withdraw_proposal(db, pid, p.user_id), user_id=p.user_id)


@router.post("/evidence/{eid}/verdict")
def weigh(eid: str, body: VerdictIn, p: Principal = Human, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = meter.weigh(db, eid, p.user_id, body.verdict)
    return {"items": meter.evidence_of(db, access.get_tickle(db, row.tickle_id, p.user_id), p.user_id)}


@router.delete("/evidence/{eid}", status_code=204)
def delete_evidence(eid: str, p: Principal = Human, db: Session = Depends(get_db)) -> None:
    meter.delete_evidence(db, eid, p.user_id)


@router.post("/report", status_code=201)
def report(body: ReportIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict[str, str]:
    return {"report_id": moderate.report(db, p.user_id, body.target, body.target_id, body.reason, body.details)}


@router.post("/remove", status_code=204)
def remove(body: RemoveIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    moderate.remove(db, p.user_id, body.target, body.target_id)


@router.get("/moderation/queue")
def staff_queue(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """Staff: what members reported, with the reported words only; never who reported or the rest of a private tickle."""
    return staffaudit.audited(db, p, "tickles.reported_view", moderate.queue(db), ("tickles_reported", None))


@router.post("/moderation/keep", status_code=204)
def staff_keep(body: StaffIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> None:
    author = moderate.keep(db, body.target, body.target_id)
    staffaudit.record(db, p, "tickles.keep", [author], (f"tickle_{body.target}", body.target_id), body.reason)


@router.post("/moderation/remove", status_code=204)
def staff_remove(body: StaffIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> None:
    author = moderate.remove(db, p.user_id, body.target, body.target_id, staff=True)
    staffaudit.record(db, p, "tickles.remove", [author], (f"tickle_{body.target}", body.target_id), body.reason)


@router.get("/{tickle_id}/canon")
def canon_page(tickle_id: str, after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200),
               p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.canon_page(db, access.get_tickle(db, tickle_id, p.user_id), p.user_id, after, limit)


@router.get("/{tickle_id}")
def get_tickle(tickle_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.tickle_view(db, access.get_tickle(db, tickle_id, p.user_id), p.user_id, full=True)


@router.patch("/{tickle_id}")
def edit_tickle(tickle_id: str, body: TickleEdit, p: Principal = Human, db: Session = Depends(get_db)) -> dict[str, Any]:
    t = access.get_tickle(db, tickle_id, p.user_id, lock=True)
    svc.edit_tickle(db, t, p.user_id, body.title, body.premise, body.visibility, body.archived)
    return views.tickle_view(db, t, p.user_id, full=True)


@router.delete("/{tickle_id}", status_code=204)
def delete_tickle(tickle_id: str, p: Principal = Human, db: Session = Depends(get_db)) -> None:
    svc.delete_tickle(db, access.get_tickle(db, tickle_id, p.user_id, lock=True), p.user_id)


@router.post("/{tickle_id}/proposals", status_code=201)
def propose(tickle_id: str, body: ProposalIn, p: Principal = Depends(require_member),
            db: Session = Depends(get_db)) -> dict[str, Any]:
    prop = svc.propose(db, tickle_id, p.user_id, body.text, body.parent_canon_id, body.branch_id, body.branch_name,
                       body.replaces_canon_id)
    return views.proposal_view(db, prop, user_id=p.user_id)


@router.get("/{tickle_id}/proposals")
def list_proposals(tickle_id: str, status: Literal["open", "accepted", "rejected", "withdrawn"] | None = None,
                   limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0),
                   p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    t = access.get_tickle(db, tickle_id, p.user_id)
    rows: list[TickleProposal] = svc.list_proposals(db, tickle_id, p.user_id, status, limit, offset)
    return {"items": [views.proposal_view(db, r, t, p.user_id) for r in rows],
            "next_offset": offset + limit if len(rows) == limit else None}


@router.post("/{tickle_id}/reality")
def rate_reality(tickle_id: str, body: RealityIn, p: Principal = Human, db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"tickle_id": tickle_id, "reality_meter": meter.rate(db, tickle_id, p.user_id, body.score)}


@router.post("/{tickle_id}/evidence", status_code=201)
def add_evidence(tickle_id: str, body: EvidenceIn, p: Principal = Human, db: Session = Depends(get_db)) -> dict[str, Any]:
    meter.add_evidence(db, tickle_id, p.user_id, body.url, body.title, body.note, body.direction)
    return {"items": meter.evidence_of(db, access.get_tickle(db, tickle_id, p.user_id), p.user_id)}
