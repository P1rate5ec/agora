"""House Exam routes. Question and answer text is for people only: an AI agent in the group can add questions (as
drafts) but can never read them, or the test would be spoiled for it."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal
from agora.core.db import get_db
from agora.fieldlimits import CODE, HASH, ID, ITEMS, NAME, TEXT, URL
from agora.modules.account.api import MemberHuman

from . import providers, results, runs, service
from .models import ExamItem, ExamRun

router = APIRouter(prefix="/houseexam", tags=["houseexam"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Provider = Annotated[str, Field(min_length=1, max_length=CODE)]
Kind = Literal["exact", "numeric", "rubric"]


class ExamIn(BaseModel):
    group_id: str = Field(max_length=ID)
    title: str = Field(min_length=1, max_length=200)
    approved_providers: list[Provider] | None = Field(default=None, max_length=ITEMS)
    store: Literal["local", "group_server"] = "local"


class ExamPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    current_run_id: str | None = Field(default=None, max_length=ID)


class ProvidersIn(BaseModel):
    approved_providers: list[Provider] = Field(max_length=ITEMS)


class ItemIn(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    reference: str = Field(min_length=1, max_length=4000)
    rubric: str = Field("", max_length=4000)
    kind: Kind = "rubric"
    tolerance: float = Field(0.0, ge=0, allow_inf_nan=False)
    relative: bool = False


class KeepIn(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    answer: str = Field(default="", max_length=4000)
    correct: bool
    correction: str = Field(default="", max_length=4000)


class MaterialIn(BaseModel):
    kind: str = Field("material", max_length=40)
    text: str = Field(max_length=TEXT)


class DraftIn(BaseModel):
    material: list[MaterialIn] = Field(min_length=1, max_length=20)


class EditsIn(BaseModel):
    question: str | None = Field(default=None, min_length=1, max_length=8000)
    reference: str | None = Field(default=None, min_length=1, max_length=4000)
    rubric: str | None = Field(default=None, max_length=4000)
    kind: Kind | None = None
    tolerance: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    relative: bool | None = None


class ReviewIn(BaseModel):
    approve: bool
    edits: EditsIn | None = None


class EndpointIn(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    api_style: Literal["openai", "anthropic"] = "openai"
    base_url: str = Field(min_length=1, max_length=300)
    model: str = Field(min_length=1, max_length=120)
    api_key: str = Field("", max_length=HASH, json_schema_extra={"writeOnly": True})


class RunIn(BaseModel):
    provider: Provider
    consent_providers: list[Provider] = Field(max_length=ITEMS)
    model_label: str = Field("", max_length=200)
    ai_grading: bool = False


class GradeIn(BaseModel):
    score: float = Field(ge=0, le=1, allow_inf_nan=False)


class RunnerResult(BaseModel):
    item_id: str = Field(max_length=ID)
    score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    graded_by: str = Field("runner", max_length=20)
    answer: str | None = Field(default=None, max_length=TEXT)


class IngestIn(BaseModel):
    bundle_id: str = Field(max_length=ID)
    digest: str = Field(max_length=HASH)
    model_label: str = Field(min_length=1, max_length=NAME)
    endpoint_note: str = Field("", max_length=URL)
    canary_leak: bool = False
    results: list[RunnerResult] = Field(min_length=1, max_length=500)


# ---- exams ----
@router.get("/exams")
def list_exams(db: DB, me: Me, group_id: str | None = Query(None, max_length=ID)) -> list[dict]:
    return service.list_exams(db, me.user_id, group_id)


@router.post("/exams")
def create_exam(body: ExamIn, db: DB, me: MemberHuman) -> dict:
    return service.exam_dict(service.create_exam(db, body.group_id, me.user_id, body.title, body.approved_providers,
                                                 store_kind=body.store))


@router.get("/storage/{group_id}")
def storage(group_id: str, db: DB, me: MemberHuman) -> dict:
    """Where a new exam of this group can keep its questions."""
    service.require_member(db, group_id, me.user_id)
    return {"local": True, "group_server": service.group_has_workspace(db, group_id)}


@router.get("/exams/{exam_id}")
def get_exam(exam_id: str, db: DB, me: Me) -> dict:
    return service.detail(db, service.get_exam(db, exam_id, me.user_id), me.user_id, me.is_agent)


@router.patch("/exams/{exam_id}")
def update_exam(exam_id: str, body: ExamPatch, db: DB, me: MemberHuman) -> dict:
    exam = service.get_open_exam(db, exam_id, me.user_id)
    return service.exam_dict(service.update_exam(db, exam, body.title, body.current_run_id))


@router.delete("/exams/{exam_id}")
def delete_exam(exam_id: str, db: DB, me: MemberHuman) -> dict:
    """Group admins only. Erases the questions, the models' answers and every run."""
    exam = service.get_exam(db, exam_id, me.user_id)
    service.require_group_admin(db, exam.group_id, me.user_id)
    service.delete_exam(db, exam)
    return {"deleted": True}


@router.put("/exams/{exam_id}/providers")
def set_providers(exam_id: str, body: ProvidersIn, db: DB, me: MemberHuman) -> dict:
    exam = service.get_exam_admin(db, exam_id, me.user_id)
    return service.exam_dict(service.set_providers(db, exam, body.approved_providers))


# ---- questions ----
@router.post("/exams/{exam_id}/items")
def add_item(exam_id: str, body: ItemIn, db: DB, me: Me) -> dict:
    exam = service.get_open_exam(db, exam_id, me.user_id)
    item = service.add_item(db, exam, me.user_id, body.model_dump(), drafted_by_ai=me.is_agent)
    return service.item_dict(db, exam, item, me.user_id, with_content=not me.is_agent)


@router.post("/exams/{exam_id}/keep")
def keep_as_test(exam_id: str, body: KeepIn, db: DB, me: MemberHuman) -> dict:
    exam = service.get_open_exam(db, exam_id, me.user_id)
    return service.item_dict(db, exam, service.keep_as_test(db, exam, me.user_id, body.question, body.answer,
                                                            body.correct, body.correction), me.user_id)


@router.post("/exams/{exam_id}/draft")
def draft(exam_id: str, body: DraftIn, db: DB, me: Me) -> list[dict]:
    exam = service.get_open_exam(db, exam_id, me.user_id)
    made = service.draft_items(db, exam, me.user_id, [m.model_dump() for m in body.material], me.is_agent)
    return [service.item_dict(db, exam, it, me.user_id, with_content=not me.is_agent) for it in made]


@router.get("/exams/{exam_id}/items")
def list_items(exam_id: str, db: DB, me: MemberHuman, status: Literal["draft", "approved", "retired"] | None = None,
               offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=300)) -> list[dict]:
    exam = service.get_exam(db, exam_id, me.user_id)
    q = select(ExamItem).where(ExamItem.exam_id == exam.id, ExamItem.status == status if status else ExamItem.status != "rejected")
    rows = db.scalars(q.order_by(ExamItem.created_at, ExamItem.id).offset(offset).limit(limit))
    return [service.item_dict(db, exam, it, me.user_id) for it in rows]


@router.post("/exams/{exam_id}/items/{item_id}/review")
def review(exam_id: str, item_id: str, body: ReviewIn, db: DB, me: MemberHuman) -> dict:
    exam = service.get_open_exam(db, exam_id, me.user_id)
    edits = body.edits.model_dump(exclude_none=True) if body.edits else None
    return service.item_dict(db, exam, service.review_item(db, exam, item_id, me.user_id, body.approve, edits), me.user_id)


@router.post("/exams/{exam_id}/items/{item_id}/retire")
def retire(exam_id: str, item_id: str, db: DB, me: MemberHuman) -> dict:
    exam = service.get_open_exam(db, exam_id, me.user_id)
    return service.item_dict(db, exam, service.retire_item(db, exam, item_id), me.user_id, with_content=False)


# ---- the group's own models ----
@router.get("/exams/{exam_id}/endpoints")
def list_endpoints(exam_id: str, db: DB, me: MemberHuman) -> list[dict]:
    exam = service.get_exam_admin(db, exam_id, me.user_id)
    return [providers.endpoint_dict(e) for e in providers.endpoints(db, exam.group_id)]


@router.post("/exams/{exam_id}/endpoints")
def add_endpoint(exam_id: str, body: EndpointIn, db: DB, me: MemberHuman) -> dict:
    exam = service.get_exam_admin(db, exam_id, me.user_id)
    return providers.endpoint_dict(providers.add_endpoint(db, exam.group_id, me.user_id, **body.model_dump()))


@router.post("/exams/{exam_id}/endpoints/{endpoint_id}/check")
def check_endpoint(exam_id: str, endpoint_id: str, db: DB, me: MemberHuman) -> dict:
    """Ask the endpoint one harmless question (never an exam question)."""
    exam = service.get_exam_admin(db, exam_id, me.user_id)
    ep = providers.get_endpoint(db, exam.group_id, endpoint_id)
    from agora.modules.moderation import api as moderation

    if not moderation.allow_action(db, me.user_id, "houseexam.check", 10, 600):
        raise HTTPException(status_code=429, detail="too many checks; wait a few minutes")
    return providers.check_endpoint(ep)


@router.delete("/exams/{exam_id}/endpoints/{endpoint_id}")
def remove_endpoint(exam_id: str, endpoint_id: str, db: DB, me: MemberHuman) -> dict:
    exam = service.get_exam_admin(db, exam_id, me.user_id)
    providers.remove_endpoint(db, exam.group_id, endpoint_id)
    return {"removed": True}


# ---- runs ----
@router.post("/exams/{exam_id}/runs")
def run(exam_id: str, body: RunIn, db: DB, me: MemberHuman) -> dict:
    """Start a run. It answers at once with status `queued`; the worker asks the questions."""
    exam = service.get_open_exam(db, exam_id, me.user_id)
    return results.run_dict(db, service.run_exam(db, exam, me.user_id, body.provider, body.consent_providers,
                                                 body.model_label, body.ai_grading), me.user_id)


@router.get("/exams/{exam_id}/runs")
def list_runs(exam_id: str, db: DB, me: Me, limit: int = Query(100, ge=1, le=200)) -> list[dict]:
    """The latest runs, oldest first."""
    exam = service.get_exam(db, exam_id, me.user_id)
    rows = list(db.scalars(select(ExamRun).where(ExamRun.exam_id == exam.id)
                           .order_by(ExamRun.created_at.desc(), ExamRun.id).limit(limit)))
    return [results.run_dict(db, r, me.user_id) for r in reversed(rows)]


@router.get("/exams/{exam_id}/runs/{run_id}")
def get_run(exam_id: str, run_id: str, db: DB, me: Me) -> dict:
    exam = service.get_exam(db, exam_id, me.user_id)
    return results.run_dict(db, runs.get_run(db, exam, run_id), me.user_id)


@router.get("/exams/{exam_id}/runs/{run_id}/answers")
def run_answers(exam_id: str, run_id: str, db: DB, me: MemberHuman, waiting: bool = False, offset: int = Query(0, ge=0),
                limit: int = Query(20, ge=1, le=50)) -> dict:
    """Question, reference answer and the model's answer, to grade or check. `waiting` = only those without a mark."""
    return results.answers(db, service.get_exam(db, exam_id, me.user_id), run_id, waiting, offset, limit)


@router.post("/exams/{exam_id}/runs/{run_id}/items/{item_id}/grade")
def grade(exam_id: str, run_id: str, item_id: str, body: GradeIn, db: DB, me: MemberHuman) -> dict:
    exam = service.get_open_exam(db, exam_id, me.user_id)
    return results.run_dict(db, results.grade_item(db, exam, run_id, item_id, body.score), me.user_id)


@router.post("/exams/{exam_id}/runs/{run_id}/cancel")
def cancel(exam_id: str, run_id: str, db: DB, me: MemberHuman) -> dict:
    exam = service.get_exam(db, exam_id, me.user_id)
    return results.run_dict(db, runs.cancel_run(db, exam, run_id), me.user_id)


@router.post("/exams/{exam_id}/runs/{run_id}/retry")
def retry(exam_id: str, run_id: str, db: DB, me: MemberHuman) -> dict:
    exam = service.get_open_exam(db, exam_id, me.user_id)
    return results.run_dict(db, runs.retry_run(db, exam, run_id), me.user_id)


@router.post("/exams/{exam_id}/runs/{run_id}/confirm")
def confirm(exam_id: str, run_id: str, db: DB, me: MemberHuman) -> dict:
    """Another member vouches for results uploaded from the group's own server."""
    exam = service.get_open_exam(db, exam_id, me.user_id)
    return results.run_dict(db, results.confirm_run(db, exam, run_id, me.user_id), me.user_id)


@router.get("/exams/{exam_id}/compare")
def compare(exam_id: str, db: DB, me: Me, current: str = Query(max_length=ID), candidate: str = Query(max_length=ID)) -> dict:
    return results.compare(db, service.get_exam(db, exam_id, me.user_id), current, candidate)


# ---- the group's own server (infra/exam-runner) ----
@router.post("/exams/{exam_id}/runner-bundle")
def runner_bundle(exam_id: str, db: DB, me: MemberHuman) -> dict:
    """The approved questions with a one-time bundle id. Save it only on the group's own server."""
    return results.export_for_runner(db, service.get_open_exam(db, exam_id, me.user_id), me.user_id)


@router.post("/exams/{exam_id}/runner-results")
def runner_results(exam_id: str, body: IngestIn, db: DB, me: MemberHuman) -> dict:
    exam = service.get_open_exam(db, exam_id, me.user_id)
    made = results.ingest_runner_results(
        db, exam, me.user_id, bundle_id=body.bundle_id, digest=body.digest, model_label=body.model_label,
        results=[r.model_dump() for r in body.results], endpoint_note=body.endpoint_note, canary_leak=body.canary_leak)
    return results.run_dict(db, made, me.user_id)
