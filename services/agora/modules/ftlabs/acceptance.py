"""Results, acceptance and hand-over. Everything here is about ONE exact model: a finished training run and the SHA-256
of its weights, measured again in the store at acceptance and at hand-over."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.auth import Principal
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import is_member, require_group_admin
from agora.core.ids import utcnow

from . import exams, training
from .common import jobs_of, lock, record, running, tell_group, tell_staff
from .models import DataSource, Engagement, EvalLink, Handover, TrainingJob
from .service import remove_files
from .storage import model_key

log = logging.getLogger("agora.ftlabs")


def finished_job(db: Session, e: Engagement, job_id: str = "") -> TrainingJob:
    """A finished model of this engagement: the named one, else the newest."""
    done = [j for j in jobs_of(db, e) if j.status == "succeeded" and j.spec.get("base_model") == e.base_model]
    job = next((j for j in done if j.id == job_id), None) if job_id else (done[-1] if done else None)
    if job is None:
        raise Conflict("There is no finished model to check yet.")
    return job


def verified_sha(e: Engagement, job: TrainingJob) -> str:
    """The recorded SHA-256, after comparing it with the bytes in the store."""
    want = (job.result or {}).get("weights_sha256") or ""
    name = (job.result or {}).get("weights_file") or ""
    try:
        have = training.get_backend().store.sha256(model_key(e.id, job.id, name)) if name else ""
    except (OSError, ValueError):
        have = ""
    if not want or have != want:
        raise Conflict("The stored model does not match its fingerprint, so it cannot be used. Ask the lab to train it again.")
    return want


# ---- results -----------------------------------------------------------------------------------------------------
def record_eval(db: Session, p: Principal, e: Engagement, run_id: str, job_id: str = "") -> EvalLink:
    e = lock(db, e)
    if e.status != "trained":
        raise Conflict("Exam results can be added once a model is trained and before it is accepted.")
    if e.acceptance_mode != "exam":
        raise Conflict("In this plan the group checks the model itself, without an exam.")
    if not exams.available():
        raise Conflict("House Exam is switched off. The lab can propose a plan where the group checks the model itself.")
    job = finished_job(db, e, job_id)
    run = exams.get_run(db, e, run_id)
    why = exams.why_not(e, job, run)
    if why:
        raise BadRequest(f"This exam run does not count. {why}")
    dup = db.scalars(select(EvalLink).where(EvalLink.engagement_id == e.id, EvalLink.run_id == run_id,
                                            EvalLink.job_id == job.id, EvalLink.terms_version == e.terms_version)).first()
    if dup is not None:
        return dup
    passed = run["score"] >= e.acceptance_threshold
    link = EvalLink(engagement_id=e.id, run_id=run_id, job_id=job.id, weights_sha256=job.result["weights_sha256"],
                    terms_version=e.terms_version, exam_version=run["exam_version"], recorded_by=p.user_id,
                    score=run["score"], passed=passed)
    db.add(link)
    db.flush()
    score = f"{round(run['score'] * 100)}%"
    record(db, e, "exam_passed" if passed else "exam_failed", p.user_id, score)
    title = f"The model {'passed' if passed else 'did not pass'} the exam ({score})"
    tell_group(db, e, "result", title, "A group admin can now accept it." if passed else "The lab can train again.", skip=p.user_id)
    tell_staff(db, e, "result", title, skip=p.user_id)
    events.publish(db, "ftlabs.evaluated", {"engagement_id": e.id, "run_id": run_id, "passed": passed})
    return link


def passing_eval(db: Session, e: Engagement, job: TrainingJob) -> EvalLink | None:
    """The latest exam result of exactly this model under the current plan, if it passed."""
    last = db.scalars(select(EvalLink).where(
        EvalLink.engagement_id == e.id, EvalLink.job_id == job.id, EvalLink.terms_version == e.terms_version,
        EvalLink.weights_sha256 == (job.result or {}).get("weights_sha256")).order_by(EvalLink.created_at.desc())).first()
    return last if last is not None and last.passed else None


def accept(db: Session, p: Principal, e: Engagement, job_id: str, weights_sha256: str, note: str = "") -> Engagement:
    """A human group admin accepts one exact model. With an exam it must have passed; without one the admin writes what
    the group checked, and the record says that no exam was used."""
    require_group_admin(db, e.group_id, p.user_id)
    e = lock(db, e)
    if e.status != "trained":
        raise Conflict("There is no finished model waiting for your decision.")
    job = finished_job(db, e, job_id)
    sha = verified_sha(e, job)
    if weights_sha256.lower() != sha:
        raise Conflict("This is not the model you were looking at. Reload the page.")
    result = passing_eval(db, e, job) if e.acceptance_mode == "exam" else None
    if e.acceptance_mode == "exam" and result is None:
        raise Conflict("This model has not passed the agreed exam yet.")
    if e.acceptance_mode == "manual":
        if len(note.strip()) < 10:
            raise BadRequest("Write in a sentence how your group checked the model.")
        if e.price_minor and e.lead_id == p.user_id:
            raise Forbidden("Another group admin has to accept a paid model from your own lab work.")
    e.status, e.accepted_job_id, e.accepted_sha256 = "accepted", job.id, sha
    e.accepted_by, e.accepted_at, e.acceptance_note = p.user_id, utcnow(), note.strip()[:2000]
    db.flush()
    record(db, e, "accepted" if result else "accepted_manually", p.user_id, e.acceptance_note)
    if result is not None:
        _report_score(db, e, job, result)
    tell_staff(db, e, "accepted", "The group accepted the model", "Next: the hand-over.", skip=p.user_id)
    tell_group(db, e, "accepted", "The model is accepted", "Next: a group admin records the hand-over.", skip=p.user_id)
    return e


def _report_score(db: Session, e: Engagement, job: TrainingJob, result: EvalLink) -> None:
    """Tell the escrow deal the score. Never for a practice or test model: no real money moves for those."""
    if not e.deal_id:
        return
    if job.practice or job.result.get("metrics", {}).get("test_only") or not running("escrow"):
        record(db, e, "payment_not_told")
        return
    from agora.modules.escrow import api as escrow_api

    try:
        with db.begin_nested():
            ms = escrow_api.deal_status(db, e.deal_id)["milestones"][0]
            escrow_api.record_score(db, e.deal_id, ms["id"], result.score, f"houseexam:{result.run_id}")
    except Exception:
        log.exception("could not report the exam score to the payment deal")
        record(db, e, "payment_not_told")


def request_changes(db: Session, p: Principal, e: Engagement, note: str) -> Engagement:
    """The group is not satisfied yet: say what is missing; the lab trains again or proposes a new plan."""
    require_group_admin(db, e.group_id, p.user_id)
    e = lock(db, e)
    if e.status != "trained":
        raise Conflict("There is no finished model waiting for your decision.")
    if not note.strip():
        raise BadRequest("Tell the lab what is missing.")
    record(db, e, "changes_requested", p.user_id, note.strip())
    tell_staff(db, e, "result", "The group asks for changes", note.strip()[:500], skip=p.user_id)
    return e


# ---- hand-over ---------------------------------------------------------------------------------------------------
def handover(db: Session, p: Principal, e: Engagement, weights_sha256: str = "", note: str = "") -> Handover:
    """Group admin records receipt of the accepted model. Ownership follows the group's rulebook (ipregistry)."""
    require_group_admin(db, e.group_id, p.user_id)
    e = lock(db, e)
    if e.status != "accepted" or not e.accepted_job_id:
        raise Conflict("Accept the model first; then record the hand-over.")
    job = finished_job(db, e, e.accepted_job_id)
    sha = verified_sha(e, job)
    if sha != e.accepted_sha256 or (weights_sha256 and weights_sha256.lower() != sha):
        raise Conflict("The file you received is not the accepted model: its fingerprint is different.")
    h = Handover(engagement_id=e.id, job_id=job.id, weights_sha256=sha, recorded_by=p.user_id, note=note.strip()[:2000],
                 owners=[{"group_id": e.group_id, "share_bps": 10000}])
    db.add(h)
    e.status = "handed_over"
    db.flush()
    _register(db, p, e, h, job)
    remove_files(db, e, data_only=True)  # the training data is not needed any more
    record(db, e, "handed_over", p.user_id)
    tell_staff(db, e, "handover", "The model was handed over", "Thank you for your work.", skip=p.user_id)
    tell_group(db, e, "handover", "The model is yours", "Download it and keep it safe. You can then remove it from Agora's "
               "training computer.", skip=p.user_id)
    events.publish(db, "ftlabs.handed_over", {"engagement_id": e.id, "group_id": e.group_id})
    return h


def the_handover(db: Session, e: Engagement) -> Handover | None:
    return db.scalars(select(Handover).where(Handover.engagement_id == e.id)).first()


def register_again(db: Session, p: Principal, e: Engagement) -> Handover:
    """Try the ownership record again (it was switched off or failed at hand-over)."""
    require_group_admin(db, e.group_id, p.user_id)
    e = lock(db, e)
    h = the_handover(db, e)
    if h is None:
        raise Conflict("The model is not handed over yet.")
    if h.registration == "registered":
        return h
    if not running("ipregistry"):
        raise Conflict("Ownership records are not switched on yet.")
    job = db.get(TrainingJob, h.job_id) if h.job_id else None
    _register(db, p, e, h, job)
    if h.registration != "registered":
        raise Conflict("The ownership record could not be made. Try again later.")
    record(db, e, "ownership_registered", p.user_id)
    return h


def _register(db: Session, p: Principal, e: Engagement, h: Handover, job: TrainingJob | None) -> None:
    """Clean Title record of the model, with each data source, its licence and its permission as provenance."""
    if not running("ipregistry"):
        h.registration = "unavailable"
        return
    from agora.modules.ipregistry import api as ip

    practice = bool(job and job.practice)
    name = ("Practice model (nothing was trained): " if practice else "Fine-tuned ") + e.base_model
    try:
        with db.begin_nested():
            t = ip.create_title(db, p.user_id, "model", name, h.weights_sha256, owners=None, group_id=e.group_id,
                                meta={"ftlabs_engagement_id": e.id, "practice": practice})
    except Exception:
        log.exception("could not register ownership of a handed-over model")
        h.registration = "failed"
        return
    h.ip_title_id, h.owners, h.registration = t.get("id"), t.get("owners", h.owners), "registered"
    used = {s.get("source_id") for s in (job.sources if job else [])}
    h.unlinked_sources = 0
    for src in db.scalars(select(DataSource).where(DataSource.engagement_id == e.id)):
        if src.id in used and not _link(db, ip, h.ip_title_id, p.user_id, src):
            h.unlinked_sources += 1
    db.flush()


def _link(db: Session, ip, title_id: str, actor: str, src: DataSource) -> bool:
    external = {"name": src.descriptor.get("name") or "data source", "kind": "dataset", "licence_as_stated": src.licence}
    for licence in (src.licence, None):  # a licence the ownership catalogue does not know is kept as stated text
        try:
            with db.begin_nested():
                ip.add_derived_from(db, title_id, actor, licence=licence, consent_ref=f"ftlabs-source:{src.id}",
                                    external=external)
            return True
        except Exception:  # noqa: BLE001, S112 - counted and shown to the group as "not linked"
            continue
    return False


# ---- files -------------------------------------------------------------------------------------------------------
def model_file(db: Session, p: Principal, e: Engagement, job_id: str, name: str) -> tuple[str, int]:
    """(store key, size) of one file of a finished model. Group members only; the name must be one the run recorded."""
    if not is_member(db, e.group_id, p.user_id):
        raise Forbidden("Only members of the group can download its model.")
    job = db.get(TrainingJob, job_id)
    files = (job.result or {}).get("files") or {} if job and job.engagement_id == e.id and job.status == "succeeded" else {}
    if name not in files or e.files_removed_at is not None:
        raise NotFound("file not found")
    key = model_key(e.id, job_id, name)
    try:
        size = training.get_backend().store.size(key)
    except (OSError, ValueError) as exc:
        raise NotFound("file not found") from exc
    record(db, e, "downloaded", p.user_id, name)
    return key, size


def remove_everything(db: Session, p: Principal, e: Engagement) -> Engagement:
    """After the hand-over a group admin removes the data and all models from Agora's training computer."""
    require_group_admin(db, e.group_id, p.user_id)
    e = lock(db, e)
    if e.status != "handed_over":
        raise Conflict("You can remove the files once the model is handed over. To stop earlier, end the engagement.")
    if e.files_removed_at is None:
        remove_files(db, e)
        record(db, e, "files_removed", p.user_id)
    return e

