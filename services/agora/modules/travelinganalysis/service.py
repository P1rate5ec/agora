"""Traveling Analysis control plane: sealed package -> owner reads the code -> run -> enforce -> owner release."""
from __future__ import annotations

import hashlib
import inspect
import os
import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import membership
from agora.core.ids import utcnow

from . import archive, policy, store
from .common import (
    OPEN,
    admins,
    audit,
    clean_text,
    is_overdue,
    iso,
    limit_rate,
    lock,
    log,
    reachable_admins,
    refuse_if_paused,
    require_human_user,
    seal,
    step_deadline,
    tell,
)
from .models import AnalysisDataset, AnalysisPackage, AnalysisResult
from .runner import RunFailed, availability, get_runner
from .view import package_dict, result_dict, results_of, role_of

__all__ = ["iso", "package_dict", "result_dict", "results_of", "role_of"]
HEX64 = re.compile(r"[0-9a-f]{64}")
RELEASE_WINDOW = timedelta(days=90)


def max_releases() -> int:
    """Released tables per requester and dataset in 90 days: many slightly different tables can be subtracted from
    each other to single out a person."""
    return int(os.environ.get("AGORA_TA_MAX_RELEASES", "5"))


def _owner_admin(db: Session, p: AnalysisPackage, user_id: str) -> None:
    m = membership(db, p.owner_group_id, user_id)
    if m is None:
        raise NotFound("this request was not found") if user_id != p.requester_id else Forbidden("data owner admins only")
    if m.role != "admin":
        raise Forbidden("data owner admins only")
    if user_id == p.requester_id:
        raise Forbidden("you sent this analysis, so another admin has to decide about it")
    require_human_user(db, user_id)


def _owner_locked(db: Session, pkg_id: str, user_id: str) -> AnalysisPackage:
    p = lock(db, pkg_id)
    _owner_admin(db, p, user_id)
    if is_overdue(p):
        raise Conflict("this request ran out of time")
    return p


def get_package(db: Session, pkg_id: str) -> AnalysisPackage:
    p = db.get(AnalysisPackage, pkg_id)
    if p is None:
        raise NotFound("this request was not found")
    return p


def _check_available() -> dict:
    a = availability()
    if not a["available"]:
        raise HTTPException(status_code=503, detail=a["text"])
    return a


# ---- requester -------------------------------------------------------------------------------------------
def submit(db: Session, requester_id: str, owner_group_id: str, title: str, code_sha256: str, manifest: dict,
           data_ref: str = "", description: str = "") -> AnalysisPackage:
    require_human_user(db, requester_id)
    if membership(db, owner_group_id, requester_id) is not None:
        raise BadRequest("use your own workspace for your own data; this is for another group's data")
    reachable_admins(db, requester_id, owner_group_id)
    languages = _check_available()["languages"]
    sha = code_sha256.lower()
    if not HEX64.fullmatch(sha):
        raise BadRequest("code_sha256 must be 64 hex characters")
    norm, problems = policy.validate_manifest(manifest or {})
    if not problems and norm["language"] not in languages:
        problems = [f"this server can only run {' or '.join(languages)}"]
    if problems:
        raise HTTPException(status_code=400, detail={"error": "manifest rejected", "problems": problems})
    if data_ref and not store.SAFE.fullmatch(data_ref):
        raise BadRequest("choose one of the group's datasets")
    limit_rate(db, requester_id, "submit", 10)
    p = AnalysisPackage(requester_id=requester_id, owner_group_id=owner_group_id,
                        title=clean_text(title, 200, "the title"),
                        description=clean_text(description, 4000, "the description", required=False),
                        data_ref=data_ref, code_sha256=sha, manifest=norm, expires_at=step_deadline())
    db.add(p)
    db.flush()
    p.seal_id = seal(db, "seal_hash", requester_id, sha, "travelinganalysis.package",
                     {"package_id": p.id, "manifest": norm})
    audit(db, p.id, requester_id, "submitted", {"code_sha256": sha, "seal_id": p.seal_id})
    events.publish(db, "travelinganalysis.submitted", {"package_id": p.id, "owner_group_id": owner_group_id})
    return p


def upload_archive(db: Session, pkg_id: str, user_id: str, data: bytes) -> dict:
    """The requester sends the code archive (tar.gz). It must hash to the sealed code_sha256 and be safe to unpack.
    Only now is there something to review, so only now the data owner hears about it."""
    p = lock(db, pkg_id)
    if role_of(db, p, user_id) != "requester":
        raise Forbidden("only the requester uploads the sealed archive")
    require_human_user(db, user_id)
    if p.status not in ("submitted", "approved") or is_overdue(p):
        raise Conflict(f"package is {p.status}")
    limit_rate(db, user_id, "upload", 60)
    if hashlib.sha256(data).hexdigest() != p.code_sha256:
        raise BadRequest("archive does not match the sealed code_sha256")
    try:
        files = archive.inspect(data, p.manifest["entrypoint"])
        info = store.save_archive(p.id, data, p.code_sha256)
    except (archive.ArchiveError, store.StoreError) as exc:
        raise BadRequest(str(exc)) from exc
    first = not p.code_files
    p.code_files = files
    audit(db, p.id, user_id, "archive_uploaded", info)
    if first:
        p.expires_at = step_deadline()
        tell(db, reachable_admins(db, user_id, p.owner_group_id), "travelinganalysis.submitted",
             "An analysis wants to run on your data", p.id)
    return {"package_id": p.id, **info, "files": files}


def withdraw(db: Session, pkg_id: str, user_id: str) -> AnalysisPackage:
    """The requester takes it back, or the data owner closes it, at any time before a result is released."""
    p = lock(db, pkg_id)
    role = role_of(db, p, user_id)
    require_human_user(db, user_id)
    if role != "requester":
        _owner_admin(db, p, user_id)
    if p.status not in OPEN:
        raise Conflict(f"package is {p.status}")
    end(db, p, "withdrawn" if role == "requester" else "closed", user_id)
    return p


def end(db: Session, p: AnalysisPackage, status: str, actor_id: str) -> None:
    """Every way a package stops: unreleased rows and the code go, both sides hear the same plain thing."""
    was_seen = bool(p.code_files)
    p.status, p.expires_at = status, None
    for r in results_of(db, p):
        if r.status != "released":
            r.rows = None
            r.status = "rejected" if r.status == "pending" else r.status
    drop_code(p)
    audit(db, p.id, actor_id, status)
    title = {"withdrawn": "An analysis was withdrawn", "closed": "The data owner closed your analysis"}.get(
        status, "An analysis ran out of time and was closed")
    people = [p.requester_id, *(admins(db, p.owner_group_id) if was_seen else [])]
    tell(db, people, "travelinganalysis.closed", title, p.id, skip=actor_id)
    db.flush()


def drop_code(p: AnalysisPackage) -> None:
    try:
        store.delete_archive(p.id)
    except (OSError, store.StoreError) as exc:  # the clean-up job tries again
        log.warning("a code archive could not be deleted (%s)", type(exc).__name__)


# ---- data owner ------------------------------------------------------------------------------------------
def code_of(db: Session, pkg_id: str, user_id: str) -> tuple[AnalysisPackage, bytes]:
    """The reviewed bytes, for the data owner's admins (who must be able to read what they approve) and the sender."""
    p = get_package(db, pkg_id)
    if role_of(db, p, user_id) != "requester":
        _owner_admin(db, p, user_id)
    require_human_user(db, user_id)
    try:
        return p, store.load_archive(p.id, p.code_sha256)
    except store.StoreError as exc:
        raise NotFound("the code is not here (not uploaded yet, or deleted after the package ended)") from exc


def review(db: Session, pkg_id: str, user_id: str, approve: bool, note: str = "", min_count: int | None = None,
           code_sha256: str | None = None) -> AnalysisPackage:
    p = _owner_locked(db, pkg_id, user_id)
    if p.status != "submitted":
        raise Conflict(f"package is {p.status}")
    if min_count is not None:
        if min_count < policy.min_count_floor():
            raise BadRequest(f"min_count cannot be below {policy.min_count_floor()}")
        p.min_count = min_count
    if approve:
        _check_available()
        try:
            store.load_archive(p.id, p.code_sha256)  # checks the stored bytes against the hash
        except store.StoreError as exc:
            raise Conflict("the code has not arrived yet, so there is nothing to approve") from exc
        if not p.code_files or (code_sha256 or "").lower() != p.code_sha256:
            raise Conflict("approve the exact code you looked at; open it again")
        p.expires_at = step_deadline()
    p.status = "approved" if approve else "rejected"
    p.reviewed_by, p.reviewed_at = user_id, utcnow()
    p.review_note = clean_text(note, 2000, "the note", required=False)
    audit(db, p.id, user_id, p.status, {"min_count": p.min_count, "code_sha256": p.code_sha256})
    if not approve:
        p.expires_at = None
        drop_code(p)
    tell(db, [p.requester_id], "travelinganalysis.reviewed", f"Your analysis was {p.status}", p.id)
    return p


def _takes_session(runner: object) -> bool:
    try:
        return "session" in inspect.signature(runner.run).parameters  # type: ignore[attr-defined]
    except (TypeError, ValueError, AttributeError):
        return False


def run(db: Session, pkg_id: str, user_id: str) -> AnalysisResult:
    p = _owner_locked(db, pkg_id, user_id)
    if p.status != "approved":
        raise Conflict(f"package is {p.status}")
    _check_available()
    limit_rate(db, user_id, "run", 50)
    r = get_runner()
    try:
        # Ground runners take `session`: the "execution" kill-switch check then reuses this transaction
        extra = {"session": db} if _takes_session(r) else {}
        table = r.run(p.id, p.code_sha256, p.manifest, p.data_ref, owner_group_id=p.owner_group_id, **extra)
    except HTTPException:  # operator kill switch (503): refuse, record nothing
        raise
    except RunFailed as exc:  # our own reason strings; never the job's output
        table = {"columns": None, "rows": None, "evidence": {**exc.evidence, "error": str(exc)}}
    except store.StoreError as exc:
        table = {"columns": None, "rows": None, "evidence": {"runner": r.name, "error": str(exc)}}
    except Exception as exc:  # noqa: BLE001 - recorded for the owner, never a 500 that hides what happened
        log.warning("traveling analysis run failed (%s)", type(exc).__name__)
        table = {"columns": None, "rows": None, "evidence": {"error": type(exc).__name__}}
    cols, rows, suppressed, violations = policy.enforce(p.manifest, p.min_count, table)
    res = AnalysisResult(package_id=p.id, columns=cols, rows=rows, suppressed_cells=suppressed,
                         violations=violations, runner=r.name, run_evidence=table.get("evidence") or {},
                         status="blocked" if violations else "pending")
    db.add(res)
    if not violations:  # a blocked run can be fixed and run again
        p.status = "ran"
        p.expires_at = step_deadline()
    db.flush()
    audit(db, p.id, user_id, "ran", {"result_id": res.id, "status": res.status, "suppressed": suppressed,
                                     "violations": violations})
    return res


def releases_so_far(db: Session, p: AnalysisPackage) -> int:
    return int(db.execute(select(func.count()).select_from(AnalysisPackage).where(
        AnalysisPackage.requester_id == p.requester_id, AnalysisPackage.owner_group_id == p.owner_group_id,
        AnalysisPackage.data_ref == p.data_ref, AnalysisPackage.id != p.id, AnalysisPackage.id.in_(
            select(AnalysisResult.package_id).where(AnalysisResult.status == "released",
                                                    AnalysisResult.decided_at >= utcnow() - RELEASE_WINDOW))
    )).scalar_one())


def decide_result(db: Session, result_id: str, user_id: str, release: bool) -> AnalysisResult:
    res = db.get(AnalysisResult, result_id)
    if res is None:
        raise NotFound("result not found")
    p = _owner_locked(db, res.package_id, user_id)
    db.refresh(res)
    if res.status != "pending" or p.status != "ran":
        raise Conflict(f"result is {res.status}")
    if release:
        refuse_if_paused(db, "exports")
        if releases_so_far(db, p) >= max_releases():
            raise Conflict(f"this person already received {max_releases()} results from this dataset in 90 days; "
                           "more could be combined to single people out")
    res.decided_by, res.decided_at = user_id, utcnow()
    p.expires_at = None
    drop_code(p)
    if not release:
        res.status, res.rows = "rejected", None
        p.status = "result_rejected"
        audit(db, p.id, user_id, "result_rejected", {"result_id": res.id})
        tell(db, [p.requester_id], "travelinganalysis.result_rejected",
             "The data owner did not release the result", p.id)
        return res
    payload = policy.canonical(res.columns, res.rows or [])
    res.sha256 = hashlib.sha256(payload).hexdigest()
    res.seal_id = seal(db, "seal_payload", user_id, payload, "travelinganalysis.result",
                       {"package_id": p.id, "result_id": res.id})
    res.status = p.status = "released"
    audit(db, p.id, user_id, "result_released", {"result_id": res.id, "sha256": res.sha256, "seal_id": res.seal_id})
    tell(db, [p.requester_id], "travelinganalysis.released", "Your analysis result is ready", p.id)
    events.publish(db, "travelinganalysis.released", {"package_id": p.id, "result_id": res.id, "seal_id": res.seal_id})
    db.flush()
    return res


def dataset_for(db: Session, group_id: str, data_ref: str) -> None:
    """A dataset kept here can only be named when that group lists it. Any other name may be a folder an operator
    placed for the group; whether it exists is not told, the run simply finds nothing."""
    d = db.get(AnalysisDataset, data_ref)
    if d is not None and (d.owner_group_id != group_id or not d.listed):
        raise NotFound("dataset not found")
