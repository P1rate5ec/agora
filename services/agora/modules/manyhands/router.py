from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_member_human
from agora.core.db import get_db
from agora.core.errors import Conflict, NotFound
from agora.core.ids import utcnow
from agora.fieldlimits import HASH, ID, ITEMS, ROWS, TEXT, Text

from . import labs as lab_svc
from . import release as rel
from . import service as svc
from . import views
from .common import OPEN, display_names, lab_for, may_reach, my_group_ids, submissions, visible
from .models import MHInvite, MHLab, MHStudy
from .terms import DISCLAIMER, RULES

router = APIRouter(prefix="/manyhands", tags=["manyhands"])
MINE_CAP = 100


class StudyIn(BaseModel):
    title: str = Field(max_length=300)
    summary: str = Field(default="", max_length=3000)
    protocol: str = Field(default="", max_length=20000)
    materials: list[Text] = Field(default_factory=list, max_length=50)
    required_methods: list[Text] = Field(default_factory=list, max_length=20)
    data_schema: dict[str, Any] = Field(default_factory=dict)
    target_labs: int = Field(default=20, ge=2, le=200)
    min_labs: int = Field(default=2, ge=2, le=200)
    ethics_required: bool = False
    deadline: datetime | None = None
    authorship_rule: str = Field("alphabetical_by_lab", max_length=TEXT)
    authorship_terms: str = Field(default="", max_length=3000)
    group_id: str | None = Field(None, max_length=ID)


class StudyPatch(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    summary: str | None = Field(default=None, max_length=3000)
    protocol: str | None = Field(default=None, max_length=20000)
    materials: list[Text] | None = Field(None, max_length=ITEMS)
    required_methods: list[Text] | None = Field(None, max_length=ITEMS)
    data_schema: dict[str, Any] | None = None
    target_labs: int | None = Field(default=None, ge=2, le=200)
    min_labs: int | None = Field(default=None, ge=2, le=200)
    ethics_required: bool | None = None
    deadline: datetime | None = None
    authorship_rule: str | None = Field(None, max_length=TEXT)
    authorship_terms: str | None = Field(default=None, max_length=3000)
    group_id: str | None = Field(None, max_length=ID)


class RecruitIn(BaseModel):
    query: str | None = Field(default=None, max_length=1000)
    limit: int = Field(default=20, ge=1, le=100)


class EthicsIn(BaseModel):
    status: str = Field("pending", max_length=16)
    reference: str = Field(default="", max_length=200)


class JoinIn(BaseModel):
    group_id: str = Field(max_length=ID)
    terms_hash: str = Field(max_length=HASH)
    signed_name: str = Field(min_length=2, max_length=200)
    ethics: EthicsIn = Field(default_factory=EthicsIn)


class RowsIn(BaseModel):
    data: list[dict[str, Any]] = Field(max_length=ROWS)


class SubmitIn(RowsIn):
    protocol_version: int
    deviations: list[Text] = Field(max_length=50)  # required; use [] to declare "no deviations"


class ReasonIn(BaseModel):
    reason: str = Field(default="", max_length=500)


class DeadlineIn(BaseModel):
    deadline: datetime


def _mine(db: Session, sid: str, p: Principal) -> MHStudy:
    """The proposer's study, locked. Anyone else gets the same 404 as for a study that does not exist."""
    s = db.scalars(select(MHStudy).where(MHStudy.id == sid, MHStudy.proposer_id == p.user_id)
                   .with_for_update()).first()
    if s is None:
        raise NotFound("study not found")
    return s


def _my_lab(db: Session, sid: str, p: Principal) -> tuple[MHStudy, MHLab]:
    s = visible(db, sid, p.user_id, lock=True)
    lab = lab_for(db, s, p.user_id)
    if lab is None:
        raise NotFound("you are not a lab in this study")
    return s, lab


def _view(db: Session, s: MHStudy, p: Principal) -> dict:
    return views.study_view(db, s, p.user_id)


@router.get("/terms-template")
def terms_template() -> dict:
    return {"rules": RULES, "text": "Every participating lab that returns valid data by the deadline is an author; "
            "the order rule is stated up front.", "disclaimer": DISCLAIMER}


@router.post("/studies", status_code=201)
def create(body: StudyIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return _view(db, svc.create_study(db, p.user_id, body.model_dump()), p)


@router.get("/studies")
def list_open(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=10_000),
              p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(MHStudy).where(MHStudy.status == "recruiting", MHStudy.deadline > utcnow(),
                                            MHStudy.proposer_id != p.user_id)
                      .order_by(MHStudy.created_at.desc(), MHStudy.id).offset(offset).limit(limit)).all()
    rows = [s for s in rows if may_reach(db, s.proposer_id, p.user_id)]
    places = lab_svc.places_taken(db, [s.id for s in rows])
    names = display_names(db, {s.proposer_id for s in rows})
    return [views.summary(s, places.get(s.id, 0), names.get(s.proposer_id, "")) for s in rows]


@router.get("/mine")
def mine(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    prop = db.scalars(select(MHStudy).where(MHStudy.proposer_id == p.user_id)
                      .order_by(MHStudy.created_at.desc()).limit(MINE_CAP)).all()
    joined = db.execute(select(MHLab, MHStudy).join(MHStudy, MHStudy.id == MHLab.study_id)
                        .where(or_(MHLab.rep_user_id == p.user_id, MHLab.group_id.in_(my_group_ids(db, p.user_id))),
                               MHStudy.proposer_id != p.user_id)
                        .order_by(MHLab.signed_at.desc()).limit(MINE_CAP)).all()
    inv = db.execute(select(MHInvite, MHStudy).join(MHStudy, MHStudy.id == MHInvite.study_id)
                     .where(MHInvite.user_id == p.user_id, MHInvite.status == "invited", MHStudy.status == "recruiting")
                     .order_by(MHInvite.created_at.desc()).limit(MINE_CAP)).all()
    inv = [(i, s) for i, s in inv if may_reach(db, s.proposer_id, p.user_id)]
    places = lab_svc.places_taken(db, [s.id for s in prop])
    return {
        "proposed": [{"id": s.id, "title": s.title, "status": s.status, "deadline": views._iso(s.deadline),
                      "labs_signed": places.get(s.id, 0), "target_labs": s.target_labs} for s in prop],
        "labs": [{"study_id": s.id, "lab_id": lab.id, "status": lab.status, "lab_name": lab.lab_name,
                  "title": s.title, "study_status": s.status, "deadline": views._iso(s.deadline),
                  "signer": lab.rep_user_id == p.user_id} for lab, s in joined],
        "invites": [{"study_id": s.id, "why": i.why, "title": s.title, "deadline": views._iso(s.deadline)}
                    for i, s in inv],
    }


@router.get("/studies/{sid}")
def get(sid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return _view(db, visible(db, sid, p.user_id), p)


@router.patch("/studies/{sid}")
def patch(sid: str, body: StudyPatch, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return _view(db, svc.edit_study(db, _mine(db, sid, p), body.model_dump(exclude_unset=True)), p)


@router.delete("/studies/{sid}", status_code=204)
def delete(sid: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> None:
    svc.delete_draft(db, _mine(db, sid, p))


@router.post("/studies/{sid}/freeze")
def freeze(sid: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return _view(db, svc.freeze(db, _mine(db, sid, p)), p)


@router.post("/studies/{sid}/close-signups")
def close_signups(sid: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return _view(db, svc.close_signups(db, _mine(db, sid, p)), p)


@router.post("/studies/{sid}/reopen-signups")
def reopen_signups(sid: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return _view(db, svc.reopen_signups(db, _mine(db, sid, p)), p)


@router.post("/studies/{sid}/deadline")
def deadline(sid: str, body: DeadlineIn, p: Principal = Depends(require_member_human),
             db: Session = Depends(get_db)) -> dict:
    return _view(db, svc.extend_deadline(db, _mine(db, sid, p), body.deadline), p)


@router.post("/studies/{sid}/cancel")
def cancel(sid: str, body: ReasonIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return _view(db, svc.cancel(db, _mine(db, sid, p), body.reason), p)


@router.post("/studies/{sid}/recruit")
def recruit(sid: str, body: RecruitIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    found = lab_svc.recruit(db, _mine(db, sid, p), body.query, body.limit)
    names = display_names(db, {x["user_id"] for x in found})
    return {"invited": [{**x, "name": names.get(x["user_id"], "A member")} for x in found]}


@router.post("/studies/{sid}/join", status_code=201)
def join(sid: str, body: JoinIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    s = visible(db, sid, p.user_id, lock=True)
    lab = lab_svc.join(db, s, p.user_id, body.group_id, body.terms_hash, body.signed_name,
                       (body.ethics.status, body.ethics.reference))
    return {"lab_id": lab.id, "status": lab.status, "signed_at": lab.signed_at.isoformat()}


@router.post("/studies/{sid}/decline")
def decline(sid: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    lab_svc.decline(db, sid, p.user_id)
    return {"status": "declined"}


@router.get("/studies/{sid}/labs")
def labs(sid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return views.lab_list(db, visible(db, sid, p.user_id), p.user_id)


@router.post("/studies/{sid}/ethics")
def ethics(sid: str, body: EthicsIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    s, lab = _my_lab(db, sid, p)
    lab = lab_svc.set_ethics(db, s, lab, p.user_id, body.status, body.reference)
    return {"ethics_status": lab.ethics_status}


@router.post("/studies/{sid}/dropout")
def dropout(sid: str, body: ReasonIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    s, lab = _my_lab(db, sid, p)
    return {"status": lab_svc.dropout(db, s, lab, p.user_id, body.reason).status}


@router.post("/studies/{sid}/submissions/check")
def check(sid: str, body: RowsIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """Validate rows without storing or sealing them."""
    s, _ = _my_lab(db, sid, p)
    if s.status not in OPEN:
        raise Conflict("the study no longer accepts data")
    errs = lab_svc.check_rows(s, body.data)
    return {"ok": not errs, "rows": len(body.data), "errors": errs}


@router.post("/studies/{sid}/submissions", status_code=201)
def submit(sid: str, body: SubmitIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    s, lab = _my_lab(db, sid, p)
    sub = lab_svc.submit(db, s, lab, p.user_id, body.data, body.protocol_version, body.deviations)
    return {"submission_id": sub.id, "sha256": sub.sha256, "seal_id": sub.seal_id, "late": sub.late}


@router.get("/studies/{sid}/submissions/mine")
def my_submission(sid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return views.my_submission(db, visible(db, sid, p.user_id), p.user_id)


@router.get("/studies/{sid}/progress")
def progress(sid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return views.progress(db, visible(db, sid, p.user_id), p.user_id)


@router.post("/studies/{sid}/release")
def release(sid: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return {"status": rel.release(db, _mine(db, sid, p)).status}


@router.post("/studies/{sid}/retry")
def retry(sid: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return _view(db, rel.retry(db, _mine(db, sid, p)), p)


@router.get("/studies/{sid}/results")
def results(sid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    s = visible(db, sid, p.user_id)
    taking_part = s.proposer_id == p.user_id or lab_for(db, s, p.user_id) is not None
    # Released on first look once due (the worker job does the same).
    if taking_part and s.status in OPEN and rel.readiness(db, s)[0] and submissions(db, sid):
        s = rel.release(db, s)
    return views.results(db, s, p.user_id)
