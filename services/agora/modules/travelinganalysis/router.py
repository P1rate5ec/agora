from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_member_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, NotFound
from agora.fieldlimits import ID

from . import archive, datasets, policy, service, store, view
from .models import AnalysisPackage, AnalysisResult
from .runner import availability

router = APIRouter(prefix="/travelinganalysis", tags=["travelinganalysis"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_member_human)]


class ColumnIn(BaseModel):
    name: str = Field(max_length=64)
    type: str = Field(max_length=16)
    values: list[Annotated[str, Field(max_length=policy.CATEGORY_MAX)]] | None = Field(
        default=None, max_length=policy.VALUES_MAX)


class OutputSchemaIn(BaseModel):
    columns: list[ColumnIn] = Field(min_length=1, max_length=policy.CAP_COLUMNS)
    max_rows: int = Field(default=100, ge=1, le=policy.CAP_ROWS)
    max_columns: int | None = Field(default=None, ge=1, le=policy.CAP_COLUMNS)
    max_bytes: int = Field(default=65_536, ge=1, le=policy.CAP_BYTES)


class ManifestIn(BaseModel):
    language: str = Field(max_length=16)
    entrypoint: str = Field(max_length=200)
    allow_free_text: bool = False
    output_schema: OutputSchemaIn


class SubmitIn(BaseModel):
    owner_group_id: str = Field(max_length=ID)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    data_ref: str = Field(min_length=1, max_length=ID)
    code_sha256: str = Field(min_length=64, max_length=64)
    manifest: ManifestIn


class ReviewIn(BaseModel):
    approve: bool
    code_sha256: str | None = Field(default=None, max_length=64)
    note: str = Field(default="", max_length=2000)
    min_count: int | None = Field(default=None, ge=1, le=1000)


class DecideIn(BaseModel):
    release: bool


class DatasetIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    listed: bool = False


class NewDatasetIn(DatasetIn):
    owner_group_id: str = Field(max_length=ID)


def _view(db: Session, p: AnalysisPackage, user_id: str) -> dict:
    return view.package_dict(db, p, view.role_of(db, p, user_id), user_id)


def _file_limit() -> int:
    from agora.core import http
    from agora.core.config import get_settings

    s = get_settings()
    big = any(p.match("/v1/travelinganalysis/packages/x/archive") for p in http.UPLOAD_PATH_PATTERNS)
    return max(s.max_body_bytes, s.upload_max_body_bytes) if big else s.max_body_bytes


@router.get("/info")
def info(me: Me) -> dict:
    """Can analyses run here, in which languages, and what are the limits?"""
    return {**availability(), "min_count_floor": policy.min_count_floor(), "max_columns": policy.CAP_COLUMNS,
            "max_rows": policy.CAP_ROWS, "max_files": archive.MAX_FILES, "max_file_bytes": _file_limit()}


# ---- datasets --------------------------------------------------------------------------------------------
@router.get("/datasets")
def list_datasets(db: DB, me: Me, group_id: str | None = Query(None, max_length=ID)) -> list[dict]:
    return datasets.list_for(db, me.user_id, group_id)


@router.post("/datasets")
def create_dataset(body: NewDatasetIn, db: DB, me: Human) -> dict:
    d = datasets.create(db, me.user_id, body.owner_group_id, body.title, body.description, body.listed)
    return datasets.view(db, d, me.user_id)


@router.put("/datasets/{dataset_id}")
def update_dataset(dataset_id: str, body: DatasetIn, db: DB, me: Human) -> dict:
    d = datasets.update(db, dataset_id, me.user_id, body.title, body.description, body.listed)
    return datasets.view(db, d, me.user_id)


@router.delete("/datasets/{dataset_id}")
def delete_dataset(dataset_id: str, db: DB, me: Human) -> dict:
    datasets.delete(db, dataset_id, me.user_id)
    return {"deleted": True}


@router.post("/datasets/{dataset_id}/files")
async def add_dataset_file(dataset_id: str, request: Request, db: DB, me: Human,
                           name: str = Query(..., max_length=100)) -> dict:
    """Raw body = one data file. Only this group's admins can see that it exists."""
    data = await request.body()

    def work() -> dict:  # never on the event loop: it waits for locks and writes files
        return datasets.view(db, datasets.add_file(db, dataset_id, me.user_id, name, data), me.user_id)

    return await run_in_threadpool(work)


@router.delete("/datasets/{dataset_id}/files")
def remove_dataset_file(dataset_id: str, db: DB, me: Human, name: str = Query(..., max_length=100)) -> dict:
    return datasets.view(db, datasets.remove_file(db, dataset_id, me.user_id, name), me.user_id)


# ---- packages --------------------------------------------------------------------------------------------
@router.post("/packages")
def submit(body: SubmitIn, db: DB, me: Human) -> dict:
    service.dataset_for(db, body.owner_group_id, body.data_ref)
    p = service.submit(db, me.user_id, body.owner_group_id, body.title, body.code_sha256,
                       body.manifest.model_dump(exclude_none=True), body.data_ref, body.description)
    return _view(db, p, me.user_id)


@router.get("/packages")
def mine(db: DB, me: Me) -> list[dict]:
    return view.list_for(db, me.user_id)


@router.get("/packages/{pkg_id}")
def get(pkg_id: str, db: DB, me: Me) -> dict:
    out = _view(db, service.get_package(db, pkg_id), me.user_id)
    if me.is_agent and out["viewer_role"] == "owner":  # unreleased results are for people
        out["results"] = [r for r in out["results"] if r["status"] == "released"]
    return out


@router.post("/packages/{pkg_id}/archive")
async def upload_archive(pkg_id: str, request: Request, db: DB, me: Human) -> dict:
    """Raw body = the code archive (tar.gz) whose sha256 is the sealed code_sha256 (requester only)."""
    if int(request.headers.get("content-length") or 0) > store.MAX_ARCHIVE_MB * 1024 * 1024:
        raise BadRequest("archive too large")
    return await run_in_threadpool(service.upload_archive, db, pkg_id, me.user_id, await request.body())


@router.get("/packages/{pkg_id}/code")
def code_file(pkg_id: str, db: DB, me: Human, path: str = Query(..., max_length=500)) -> dict:
    """One file of the uploaded code as text, for reading before approving."""
    _p, data = service.code_of(db, pkg_id, me.user_id)
    try:
        return archive.read_file(data, path)
    except archive.ArchiveError as exc:
        raise NotFound(str(exc)) from exc


@router.get("/packages/{pkg_id}/archive")
def download_archive(pkg_id: str, db: DB, me: Human) -> Response:
    p, data = service.code_of(db, pkg_id, me.user_id)
    return Response(data, media_type="application/gzip", headers={
        "Content-Disposition": f'attachment; filename="analysis-{p.code_sha256[:12]}.tar.gz"',
        "X-Content-Type-Options": "nosniff"})


@router.post("/packages/{pkg_id}/review")
def review(pkg_id: str, body: ReviewIn, db: DB, me: Human) -> dict:
    p = service.review(db, pkg_id, me.user_id, body.approve, body.note, body.min_count, body.code_sha256)
    return _view(db, p, me.user_id)


@router.post("/packages/{pkg_id}/run")
def run(pkg_id: str, db: DB, me: Human) -> dict:
    return view.result_dict(service.run(db, pkg_id, me.user_id), "owner")


@router.post("/packages/{pkg_id}/withdraw")
def withdraw(pkg_id: str, db: DB, me: Human) -> dict:
    return _view(db, service.withdraw(db, pkg_id, me.user_id), me.user_id)


@router.post("/results/{result_id}/decide")
def decide(result_id: str, body: DecideIn, db: DB, me: Human) -> dict:
    return view.result_dict(service.decide_result(db, result_id, me.user_id, body.release), "owner")


@router.get("/results/{result_id}")
def get_result(result_id: str, db: DB, me: Me) -> dict:
    res = db.get(AnalysisResult, result_id)
    if res is None:
        raise NotFound("result not found")
    p = service.get_package(db, res.package_id)
    role = view.role_of(db, p, me.user_id)
    if (role != "owner" or me.is_agent) and res.status != "released":
        raise NotFound("result not found")
    return view.result_dict(res, role, me.user_id in view.admins(db, p.owner_group_id))


@router.get("/packages/{pkg_id}/audit")
def audit(pkg_id: str, db: DB, me: Me) -> list[dict]:
    p = service.get_package(db, pkg_id)
    return view.audit_view(db, p, view.role_of(db, p, me.user_id), me.user_id)
