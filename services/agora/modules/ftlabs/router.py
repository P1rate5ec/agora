from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human, require_human, require_member_human
from agora.core.db import get_db
from agora.core.groups import groups_of, is_member
from agora.fieldlimits import CODE, ID, LINE, NAME, TEXT
from agora.modules.staffaudit import api as staffaudit

from . import acceptance, cards, exams, jobs, service, sources, training, views
from .common import is_staff
from .models import Engagement, EvalLink, Lab, LabStaff

router = APIRouter(prefix="/ftlabs", tags=["ftlabs"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Admin = Annotated[Principal, Depends(require_human)]  # the service checks the admin role
Member = Annotated[Principal, Depends(require_member_human)]
Adult = Annotated[Principal, Depends(require_adult_human)]  # agreements, prices and ownership: 18 or older
Location = Literal["group_workspace", "agora_managed"]
SHA = r"^[0-9a-fA-F]{64}$"


class LabIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    field: str = Field(min_length=1, max_length=80)
    capacity: int = Field(3, ge=1, le=1000)
    description: str = Field("", max_length=TEXT)


class LabPatch(BaseModel):
    capacity: int | None = Field(None, ge=1, le=1000)
    description: str | None = Field(None, max_length=TEXT)


class StaffIn(BaseModel):
    user_id: str = Field(max_length=ID)
    title: str = Field("expert", max_length=NAME)


class RequestIn(BaseModel):
    group_id: str = Field(max_length=ID)
    goal: str = Field(min_length=1, max_length=4000)
    base_model: str = Field("", max_length=200)  # empty: the lab suggests one
    training_location: Location = "group_workspace"


class MilestoneIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due: str | None = Field(None, max_length=10, pattern=r"^(\d{4}-\d{2}-\d{2})?$")


class ScopeIn(BaseModel):
    milestones: list[MilestoneIn] = Field(default_factory=list, max_length=20)
    acceptance_mode: Literal["exam", "manual"] = "exam"
    acceptance_exam_id: str = Field("", max_length=ID)
    acceptance_threshold: float = 0.0
    price_minor: int = Field(0, ge=0, le=1_000_000_000)
    currency: str = Field("USD", max_length=CODE)
    base_model: str = Field("", max_length=200)
    training_location: Location | None = None
    plan_note: str = Field("", max_length=LINE)
    plan_spec: dict | None = None


class AgreeIn(BaseModel):
    terms_sha256: str = Field(pattern=SHA, max_length=64)


class NoteIn(BaseModel):
    note: str = Field("", max_length=LINE)


class SourceIn(BaseModel):
    descriptor: dict
    licence: str = Field(max_length=CODE)
    licence_note: str = Field("", max_length=1000)
    consent_basis: str = Field(max_length=TEXT)
    sha256: str | None = Field(default=None, pattern=SHA, max_length=64)


class ConfirmIn(BaseModel):
    consent_basis: str = Field(max_length=TEXT)


class CardIn(BaseModel):
    kind: Literal["dataset", "model"]
    content: dict


class JobIn(BaseModel):
    spec: dict = Field(default_factory=dict)  # empty: the settings of the agreed plan


class EvalIn(BaseModel):
    run_id: str = Field(max_length=ID)
    job_id: str = Field("", max_length=ID)  # empty: the newest finished model


class AcceptIn(BaseModel):
    job_id: str = Field(max_length=ID)
    weights_sha256: str = Field(pattern=SHA, max_length=64)
    note: str = Field("", max_length=2000)


class HandoverIn(BaseModel):
    weights_sha256: str = Field("", pattern=r"^([0-9a-fA-F]{64})?$", max_length=64)
    note: str = Field("", max_length=2000)


def _audit(db: Session, me: Principal, action: str, e: Engagement) -> None:
    """Lab staff acting on, or reading, a group they do not belong to."""
    if is_staff(db, me, e.lab_id) and not is_member(db, e.group_id, me.user_id):
        staffaudit.record(db, me, f"ftlabs.{action}", [e.requested_by], ("ftlabs_engagement", e.id))


def _load(db: Session, me: Principal, eid: str, action: str = "") -> Engagement:
    e = service.get_engagement(db, me, eid)
    if action:
        _audit(db, me, action, e)
    return e


def _full(db: Session, me: Principal, e: Engagement) -> dict:
    db.flush()
    return views.engagement_dict(db, e, me)


@router.get("/options")
def options(_: Me) -> dict:
    return service.options()


@router.post("/estimate")
def estimate(body: JobIn, _: Me) -> dict:
    from agora.core.errors import BadRequest

    try:
        return training.estimate(training.validate_spec({"base_model": "estimate", **body.spec}))
    except ValueError as exc:
        raise BadRequest(str(exc)) from exc


# ---- labs --------------------------------------------------------------------------------------------------------
@router.get("/labs")
def labs(db: DB, me: Me) -> list[dict]:
    return [views.lab_dict(db, lab, me) for lab in db.scalars(select(Lab).order_by(Lab.name))]


@router.post("/labs")
def create_lab(body: LabIn, db: DB, me: Admin) -> dict:
    lab = service.create_lab(db, me, body.name, body.field, body.capacity, body.description)
    staffaudit.record(db, me, "ftlabs.lab_create", (), ("ftlabs_lab", lab.id))
    return views.lab_dict(db, lab, me)


@router.patch("/labs/{lab_id}")
def update_lab(lab_id: str, body: LabPatch, db: DB, me: Admin) -> dict:
    lab = service.update_lab(db, me, lab_id, body.capacity, body.description)
    staffaudit.record(db, me, "ftlabs.lab_update", (), ("ftlabs_lab", lab.id))
    return views.lab_dict(db, lab, me)


@router.post("/labs/{lab_id}/staff")
def add_staff(lab_id: str, body: StaffIn, db: DB, me: Admin) -> dict:
    s = service.add_staff(db, me, lab_id, body.user_id, body.title)
    staffaudit.record(db, me, "ftlabs.staff_add", [body.user_id], ("ftlabs_lab", lab_id))
    return {"lab_id": s.lab_id, "user_id": s.user_id, "title": s.title, "name": views.Names(db)(s.user_id)}


@router.delete("/labs/{lab_id}/staff/{user_id}")
def remove_staff(lab_id: str, user_id: str, db: DB, me: Admin) -> dict:
    service.remove_staff(db, me, lab_id, user_id)
    staffaudit.record(db, me, "ftlabs.staff_remove", [user_id], ("ftlabs_lab", lab_id))
    return {"ok": True}


@router.post("/labs/{lab_id}/engagements")
def request(lab_id: str, body: RequestIn, db: DB, me: Member) -> dict:
    e = service.request(db, me, lab_id, body.group_id, body.goal, body.base_model, body.training_location)
    return _full(db, me, e)


# ---- engagements -------------------------------------------------------------------------------------------------
@router.get("/engagements")
def mine(db: DB, me: Me) -> list[dict]:
    """Engagements of my groups, and those of the labs I work for. Newest first."""
    gids = [g.id for g in groups_of(db, me.user_id)]
    lab_ids = [i for i in db.scalars(select(LabStaff.lab_id).where(LabStaff.user_id == me.user_id)) if is_staff(db, me, i)]
    if not gids and not lab_ids:
        return []
    rows = db.scalars(select(Engagement).where(or_(Engagement.group_id.in_(gids), Engagement.lab_id.in_(lab_ids)))
                      .order_by(Engagement.updated_at.desc()).limit(200))
    return [views.engagement_row(db, e, me) for e in rows]


@router.get("/engagements/{eid}")
def get(eid: str, db: DB, me: Me) -> dict:
    return _full(db, me, _load(db, me, eid, "view"))


@router.get("/engagements/{eid}/progress")
def progress(eid: str, db: DB, me: Me) -> dict:
    """Small answer for a page that refreshes itself while training runs."""
    e = _load(db, me, eid)
    names = views.Names(db)
    return {"status": e.status, "jobs": [{k: d[k] for k in ("id", "status", "progress", "stopping", "queue_position")}
                                         for d in (views.job_dict(db, j, names) for j in jobs.jobs_of(db, e))]}


@router.post("/engagements/{eid}/scope")
def scope(eid: str, body: ScopeIn, db: DB, me: Adult) -> dict:
    e = service.scope(db, me, _load(db, me, eid, "plan"), milestones=[m.model_dump() for m in body.milestones],
                      mode=body.acceptance_mode, exam_id=body.acceptance_exam_id, threshold=body.acceptance_threshold,
                      price_minor=body.price_minor, currency=body.currency, base_model=body.base_model,
                      training_location=body.training_location or "", plan_note=body.plan_note, plan_spec=body.plan_spec)
    return _full(db, me, e)


@router.post("/engagements/{eid}/agree")
def agree(eid: str, body: AgreeIn, db: DB, me: Adult) -> dict:
    return _full(db, me, service.agree(db, me, _load(db, me, eid), body.terms_sha256))


@router.post("/engagements/{eid}/end")
def end(eid: str, body: NoteIn, db: DB, me: Member) -> dict:
    return _full(db, me, service.end(db, me, _load(db, me, eid, "end"), body.note))


@router.post("/engagements/{eid}/milestones/{index}/{state}")
def milestone(eid: str, index: int, state: Literal["done", "open"], db: DB, me: Member) -> dict:
    return _full(db, me, service.set_milestone(db, me, _load(db, me, eid, "milestone"), index, state == "done"))


@router.post("/engagements/{eid}/cards")
def add_card(eid: str, body: CardIn, db: DB, me: Me) -> dict:
    c = cards.add_card(db, me, _load(db, me, eid, "card"), body.kind, body.content)
    return {"id": c.id, "kind": c.kind, "version": c.version}


# ---- data --------------------------------------------------------------------------------------------------------
def _source(db: Session, me: Principal, eid: str, s) -> dict:
    return views.source_dict(service.get_engagement(db, me, eid), s, views.Names(db), me.user_id)


@router.post("/engagements/{eid}/sources")
def add_source(eid: str, body: SourceIn, db: DB, me: Member) -> dict:
    s = sources.add_source(db, me, _load(db, me, eid), body.descriptor, body.licence, body.consent_basis, body.sha256,
                           body.licence_note)
    return _source(db, me, eid, s)


@router.post("/engagements/{eid}/sources/{sid}/confirm")
def confirm_source(eid: str, sid: str, body: ConfirmIn, db: DB, me: Member) -> dict:
    return _source(db, me, eid, sources.confirm(db, me, _load(db, me, eid), sid, body.consent_basis))


@router.post("/engagements/{eid}/sources/{sid}/file")
def put_file(eid: str, sid: str, db: DB, me: Member, file: Annotated[UploadFile, File()]) -> dict:
    """The data file itself: plain text, one example per line. Kept only on the training computer."""
    data = file.file.read(sources.MAX_FILE_BYTES + 1)
    return _source(db, me, eid, sources.store_file(db, me, _load(db, me, eid), sid, data))


@router.get("/my-sources")
def my_sources(db: DB, me: Me) -> list[dict]:
    return sources.mine(db, me.user_id)


@router.post("/sources/{sid}/withdraw")
def withdraw_source(sid: str, db: DB, me: Admin) -> dict:
    s = sources.withdraw(db, me, sid)
    return {"id": s.id, "status": s.status}


# ---- training ----------------------------------------------------------------------------------------------------
def _job(db: Session, j) -> dict:
    db.flush()
    return views.job_dict(db, j, views.Names(db))


@router.post("/engagements/{eid}/jobs")
def submit_job(eid: str, body: JobIn, db: DB, me: Member) -> dict:
    return _job(db, jobs.submit(db, me, _load(db, me, eid, "train"), body.spec))


@router.post("/engagements/{eid}/jobs/{jid}/cancel")
def cancel_job(eid: str, jid: str, db: DB, me: Member) -> dict:
    return _job(db, jobs.cancel(db, me, _load(db, me, eid, "stop_training"), jid))


@router.post("/engagements/{eid}/jobs/{jid}/retry")
def retry_job(eid: str, jid: str, db: DB, me: Member) -> dict:
    return _job(db, jobs.retry(db, me, _load(db, me, eid, "train"), jid))


@router.get("/engagements/{eid}/jobs/{jid}/files/{name}")
def download(eid: str, jid: str, name: str, db: DB, me: Member) -> StreamingResponse:
    key, size = acceptance.model_file(db, me, _load(db, me, eid), jid, name)
    return StreamingResponse(training.get_backend().store.chunks(key), media_type="application/octet-stream",
                             headers={"Content-Disposition": f'attachment; filename="{name}"', "Content-Length": str(size),
                                      "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


# ---- results, acceptance, hand-over ------------------------------------------------------------------------------
@router.get("/engagements/{eid}/exams")
def exam_choices(eid: str, db: DB, me: Me) -> list[dict]:
    """The group's own exams a plan can name (title, version, number of questions; never the questions)."""
    e = _load(db, me, eid, "exams")
    return [{k: x[k] for k in ("id", "title", "version", "questions", "last_run_at")} for x in exams.exams_for(db, e.group_id)]


@router.get("/engagements/{eid}/jobs/{jid}/exam-runs")
def exam_runs(eid: str, jid: str, db: DB, me: Me) -> list[dict]:
    e = _load(db, me, eid, "exams")
    return exams.runs_for(db, e, jobs.get_job(db, e, jid))


def _eval(v: EvalLink) -> dict:
    return {"id": v.id, "run_id": v.run_id, "job_id": v.job_id, "score": v.score, "passed": v.passed, "status": v.status}


@router.post("/engagements/{eid}/evals")
def record_eval(eid: str, body: EvalIn, db: DB, me: Member) -> dict:
    v = acceptance.record_eval(db, me, _load(db, me, eid, "result"), body.run_id, body.job_id)
    return _eval(v)


@router.post("/engagements/{eid}/evals/{link_id}/{answer}")
def answer_eval(eid: str, link_id: str, answer: Literal["confirm", "refuse"], body: NoteIn, db: DB, me: Member) -> dict:
    """The other side (group or lab) says whether the linked exam run really tested this model."""
    return _eval(acceptance.answer_eval(db, me, _load(db, me, eid, "result"), link_id, answer == "confirm", body.note))


@router.post("/engagements/{eid}/accept")
def accept(eid: str, body: AcceptIn, db: DB, me: Adult) -> dict:
    return _full(db, me, acceptance.accept(db, me, _load(db, me, eid), body.job_id, body.weights_sha256, body.note))


@router.post("/engagements/{eid}/request-changes")
def request_changes(eid: str, body: NoteIn, db: DB, me: Member) -> dict:
    return _full(db, me, acceptance.request_changes(db, me, _load(db, me, eid), body.note))


@router.post("/engagements/{eid}/handover")
def handover(eid: str, body: HandoverIn, db: DB, me: Adult) -> dict:
    e = _load(db, me, eid)
    h = acceptance.handover(db, me, e, body.weights_sha256, body.note)
    return views.handover_dict(h, views.Names(db), e, "")


@router.post("/engagements/{eid}/handover/register")
def register_ownership(eid: str, db: DB, me: Adult) -> dict:
    e = _load(db, me, eid)
    return views.handover_dict(acceptance.register_again(db, me, e), views.Names(db), e, "")


@router.post("/engagements/{eid}/remove-files")
def remove_files(eid: str, db: DB, me: Member) -> dict:
    return _full(db, me, acceptance.remove_everything(db, me, _load(db, me, eid)))
