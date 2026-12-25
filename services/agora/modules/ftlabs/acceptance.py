"""Results, acceptance and hand-over. Everything here is about ONE exact model: a finished training run and the SHA-256
of its weights, measured again in the store at acceptance and at hand-over."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.auth import Principal
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import get_group, is_member, require_group_admin
from agora.core.ids import utcnow

from . import exams, training
from .common import is_staff, jobs_of, lock, record, running, tell_group, tell_staff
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
    """The recorded SHA-256, after comparing every file of the model with the bytes in the store (a large model has
    its weights in several files, and its settings and word list change what it does)."""
    result = job.result or {}
    want, files = result.get("weights_sha256") or "", result.get("files") or {}
    ok = bool(want) and (files.get(result.get("weights_file")) or {}).get("sha256") == want
    try:
        ok = ok and training.collect_files(training.get_backend().store, e.id, job.id) == files
    except (OSError, ValueError):
        ok = False
    if not ok:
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
    if exams.newest_counting(db, e, job) != run_id:
        raise Conflict("The exam was run on this model again since. Only the latest run counts.")
    side = _side(db, p, e)
    dup = db.scalars(select(EvalLink).where(EvalLink.engagement_id == e.id, EvalLink.run_id == run_id,
                                            EvalLink.job_id == job.id, EvalLink.terms_version == e.terms_version,
                                            EvalLink.status != "refused")).first()
    if dup is not None:
        return dup
    link = EvalLink(engagement_id=e.id, run_id=run_id, job_id=job.id, weights_sha256=job.result["weights_sha256"],
                    terms_version=e.terms_version, exam_version=run["exam_version"], recorded_by=p.user_id,
                    recorded_side=side, score=run["score"], passed=run["score"] >= e.acceptance_threshold)
    db.add(link)
    db.flush()
    record(db, e, "exam_linked", p.user_id, _score(link))
    tell, who = (tell_group, "a group member") if side == "lab" else (tell_staff, "the lab")
    tell(db, e, "result", f"Confirm an exam result ({_score(link)})",
         f"It counts once {who} confirms that this run really tested the trained model.", skip=p.user_id)
    return link


def _score(link: EvalLink) -> str:
    return f"{round(link.score * 100)}%"


def _side(db: Session, p: Principal, e: Engagement) -> str:
    """Lab staff speak for the lab, also when they are a member of the group."""
    return "lab" if is_staff(db, p, e.lab_id) else "group"


def may_answer(db: Session, p: Principal, e: Engagement, link: EvalLink) -> bool:
    return (e.status == "trained" and link.status == "waiting" and link.terms_version == e.terms_version
            and not p.is_agent and link.recorded_by != p.user_id and link.recorded_side != _side(db, p, e))


def answer_eval(db: Session, p: Principal, e: Engagement, link_id: str, confirm: bool, note: str = "") -> EvalLink:
    """The other side says whether the linked run really tested this model. Only then does the result count."""
    e = lock(db, e)
    link = db.get(EvalLink, link_id, populate_existing=True)
    if link is None or link.engagement_id != e.id:
        raise NotFound("result not found")
    if link.status != "waiting":
        raise Conflict("This result was already answered.")
    if e.status != "trained" or link.terms_version != e.terms_version:
        raise Conflict("This result belongs to an earlier plan or an earlier step, so it no longer counts.")
    if not may_answer(db, p, e, link):
        raise Forbidden("Someone from the other side, the group or the lab, has to answer this.")
    if not confirm and not note.strip():
        raise BadRequest("Say in a sentence why this result does not belong to the model.")
    link.status, link.answered_by, link.answered_at = "confirmed" if confirm else "refused", p.user_id, utcnow()
    link.answer_note = note.strip()[:1000]
    db.flush()
    if not confirm:
        record(db, e, "exam_link_refused", p.user_id, link.answer_note)
        title = "An exam result was refused"
        tell_group(db, e, "result", title, link.answer_note[:500], skip=p.user_id)
        tell_staff(db, e, "result", title, link.answer_note[:500], skip=p.user_id)
        return link
    record(db, e, "exam_passed" if link.passed else "exam_failed", p.user_id, _score(link))
    title = f"The model {'passed' if link.passed else 'did not pass'} the exam ({_score(link)})"
    tell_group(db, e, "result", title, "A group admin can now accept it." if link.passed else "The lab can train again.",
               skip=p.user_id)
    tell_staff(db, e, "result", title, skip=p.user_id)
    events.publish(db, "ftlabs.evaluated", {"engagement_id": e.id, "run_id": link.run_id, "passed": link.passed})
    return link


def passing_eval(db: Session, e: Engagement, job: TrainingJob) -> EvalLink | None:
    """The latest exam result of exactly this model under the current plan, if both sides stand behind it and it
    passed. A newer result that still waits for an answer comes first, so a worse one cannot be left unanswered."""
    last = db.scalars(select(EvalLink).where(
        EvalLink.engagement_id == e.id, EvalLink.job_id == job.id, EvalLink.terms_version == e.terms_version,
        EvalLink.weights_sha256 == (job.result or {}).get("weights_sha256"), EvalLink.status != "refused")
        .order_by(EvalLink.created_at.desc(), EvalLink.id.desc())).first()
    return last if last is not None and last.passed and last.status == "confirmed" else None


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
        raise Conflict("This model has not passed the agreed exam yet, or the result still waits for the other side.")
    if result is not None and exams.available() and exams.newest_counting(db, e, job) not in ("", result.run_id):
        raise Conflict("The exam was run on this model again since. Add the latest result first.")
    if e.acceptance_mode == "manual":
        if len(note.strip()) < 10:
            raise BadRequest("Write in a sentence how your group checked the model.")
        if e.price_minor and e.lead_id == p.user_id:
            raise Forbidden("Another group admin has to accept a paid model from your own lab work.")
    e.status, e.accepted_job_id, e.accepted_sha256 = "accepted", job.id, sha
    e.accepted_by, e.accepted_at, e.acceptance_note = p.user_id, utcnow(), note.strip()[:2000]
    db.flush()
    record(db, e, "accepted" if result else "accepted_manually", p.user_id, e.acceptance_note)
    if e.deal_id:
        record(db, e, "payment_separate")  # acceptance never moves money: both sides sign off on the deal itself
    pay = " Payment is not moved by this: both sides sign off on the payment deal's own page." if e.deal_id else ""
    tell_staff(db, e, "accepted", "The group accepted the model", "Next: the hand-over." + pay, skip=p.user_id)
    tell_group(db, e, "accepted", "The model is accepted", "Next: a group admin records the hand-over." + pay, skip=p.user_id)
    return e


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


def _owners(db: Session, e: Engagement) -> list[dict] | None:
    """None when the group's rulebook says who owns what; otherwise the group itself, not the admin who clicked."""
    try:
        from agora.modules.rulebooks import api as rulebooks

        if rulebooks.default_owners(db, e.group_id, None):
            return None
    except ImportError:
        pass
    return [{"user_id": None, "name": get_group(db, e.group_id).name, "share_bps": 10000, "basis": "The group's own model"}]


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
            t = ip.create_title(db, p.user_id, "model", name, h.weights_sha256, owners=_owners(db, e),
                                group_id=e.group_id,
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

