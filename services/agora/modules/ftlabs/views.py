"""What each side sees. People and groups by name; no server paths, backend references or raw errors."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.groups import is_member
from agora.core.ids import utcnow
from agora.core.models import Group, User

from . import basemodels, exams, failures, jobs, sources
from .acceptance import may_answer, passing_eval
from .common import OPEN, aware, is_group_admin, is_staff, jobs_of, places_free, terms, terms_sha256
from .models import Card, DataSource, Engagement, EvalLink, Handover, HistoryEntry, Lab, LabStaff, TrainingJob


def _iso(dt) -> str | None:
    d = aware(dt)
    return d.isoformat() if d else None


class Names:
    """Display names, looked up once per answer."""

    def __init__(self, db: Session):
        self.db, self.seen = db, {}

    def __call__(self, user_id: str | None) -> str:
        if not user_id:
            return ""
        if user_id not in self.seen:
            u = self.db.get(User, user_id)
            self.seen[user_id] = "A former member" if u is None or u.status == "deleted" else u.display_name or "A member"
        return self.seen[user_id]


def lab_dict(db: Session, lab: Lab, p: Principal | None = None) -> dict:
    names = Names(db)
    admin = bool(p and p.is_admin)
    team = db.scalars(select(LabStaff).where(LabStaff.lab_id == lab.id).order_by(LabStaff.created_at))
    return {"id": lab.id, "name": lab.name, "field": lab.field, "capacity": lab.capacity, "description": lab.description,
            "free_places": places_free(db, lab), "is_team": bool(p and is_staff(db, p, lab.id)),
            "staff": [{"name": names(s.user_id), "title": s.title, **({"user_id": s.user_id} if admin else {})}
                      for s in team]}


def job_dict(db: Session, j: TrainingJob, names: Names) -> dict:
    result = j.result or {}
    return {"id": j.id, "status": j.status, "progress": j.progress, "practice": j.practice, "attempts": j.attempts,
            "stopping": j.cancel_requested and j.status == "running", "queue_position": jobs.queue_position(db, j),
            "spec": j.spec, "estimate": j.estimate, "failure": failures.text(j.failure_code),
            "source_ids": [s.get("source_id") for s in j.sources or []], "submitted_by": names(j.submitted_by),
            "created_at": _iso(j.created_at), "started_at": _iso(j.started_at), "finished_at": _iso(j.finished_at),
            "model_tag": exams.model_tag(j) if j.status == "succeeded" else "",
            "result": {"metrics": result.get("metrics") or {}, "weights_sha256": result.get("weights_sha256"),
                       "weights_file": result.get("weights_file"),
                       "files": [{"name": n, **f} for n, f in sorted((result.get("files") or {}).items())]}
            if j.status == "succeeded" else {}}


def source_dict(e: Engagement, s: DataSource, names: Names, viewer_id: str | None = None) -> dict:
    consent = s.consent or {}
    return {"id": s.id, "descriptor": s.descriptor, "licence": s.licence, "licence_note": s.licence_note,
            "consent": {"by": names(consent.get("by")), "basis": consent.get("basis", ""), "at": consent.get("at")},
            "status": sources.why_unusable(e, s) or "active", "sha256": s.sha256, "added_by": names(s.added_by),
            "file_ready": sources.file_ready(e, s), "stored_bytes": s.stored_bytes, "withdrawn_at": _iso(s.withdrawn_at),
            "mine": viewer_id is not None and viewer_id in (s.added_by, s.confirmed_by)}


def handover_dict(h: Handover, names: Names, e: Engagement, group_name: str) -> dict:
    owners = [{"name": o.get("name") or (group_name if o.get("group_id") == e.group_id else names(o.get("user_id"))),
               "share_bps": o.get("share_bps", 0)} for o in h.owners or []]
    return {"weights_sha256": h.weights_sha256, "owners": owners, "ip_title_id": h.ip_title_id, "job_id": h.job_id,
            "registration": h.registration, "unlinked_sources": h.unlinked_sources, "note": h.note,
            "recorded_by": names(h.recorded_by), "at": _iso(h.created_at)}


def _names_of(db: Session, e: Engagement) -> tuple[str, str]:
    lab, group = db.get(Lab, e.lab_id), db.get(Group, e.group_id)
    return (lab.name if lab else "A lab"), (group.name if group else "A group")


def engagement_row(db: Session, e: Engagement, p: Principal) -> dict:
    """One line of a list."""
    lab, group = _names_of(db, e)
    return {"id": e.id, "lab_id": e.lab_id, "lab_name": lab, "group_id": e.group_id, "group_name": group, "goal": e.goal,
            "status": e.status, "created_at": _iso(e.created_at), "updated_at": _iso(e.updated_at),
            "as_group": is_member(db, e.group_id, p.user_id), "as_staff": is_staff(db, p, e.lab_id)}


def permissions(db: Session, e: Engagement, p: Principal) -> dict:
    """What this person may do now. The routes check it again; this only decides which buttons show."""
    member, admin = is_member(db, e.group_id, p.user_id), is_group_admin(db, e.group_id, p.user_id)
    staff = is_staff(db, p, e.lab_id)
    live = any(j.status in jobs.LIVE for j in jobs_of(db, e))
    st, human = e.status, not p.is_agent
    return {
        "is_member": member, "is_group_admin": admin, "is_staff": staff,
        "plan": human and staff and st in ("requested", "scoped", "agreed", "trained"),
        "agree": human and admin and st == "scoped" and not (e.price_minor > 0 and e.lead_id == p.user_id),
        "add_data": human and member and st in OPEN and st != "accepted",
        "train": human and staff and st in ("agreed", "trained") and not live,
        "stop_training": human and (staff or admin) and live,
        "add_result": human and st == "trained" and e.acceptance_mode == "exam" and exams.available(),
        "decide": human and admin and st == "trained",
        "hand_over": human and admin and st == "accepted",
        "register": human and admin and st == "handed_over",
        "remove_files": human and admin and st == "handed_over" and e.files_removed_at is None,
        "end": human and st in OPEN and (staff or admin or (st == "requested" and e.requested_by == p.user_id)),
    }


def engagement_dict(db: Session, e: Engagement, p: Principal | None = None) -> dict:
    names = Names(db)
    lab, group = _names_of(db, e)
    q = lambda m: list(db.scalars(select(m).where(m.engagement_id == e.id).order_by(m.created_at, m.id)))
    all_jobs = jobs_of(db, e)
    base = basemodels.get(e.base_model)
    evals = q(EvalLink)
    return {
        "id": e.id, "lab_id": e.lab_id, "lab_name": lab, "group_id": e.group_id, "group_name": group, "goal": e.goal,
        "status": e.status, "requested_by": names(e.requested_by), "created_at": _iso(e.created_at),
        "base_model": e.base_model, "base_model_info": base.public() if base else None,
        "training_location": e.training_location, "team": [names(u) for u in e.staff_ids or []],
        "terms": {**terms(e), "sha256": terms_sha256(e), "agreed": e.agreed_terms_sha256 == terms_sha256(e),
                  "questions": len(e.acceptance_exam_items or []), "proposed_by": names(e.lead_id)} if e.terms_version else None,
        "plan_estimate": _estimate(e.plan_spec), "agreed_by": names(e.agreed_by),
        "milestones": e.milestones,
        "acceptance": {"mode": e.acceptance_mode, "exam_id": e.acceptance_exam_id, "threshold": e.acceptance_threshold},
        "price_minor": e.price_minor, "currency": e.currency, "deal_id": e.deal_id,
        "end_reason": e.end_reason, "files_removed_at": _iso(e.files_removed_at),
        "sources": [source_dict(e, s, names, p.user_id if p else None) for s in q(DataSource)],
        "cards": [{"id": c.id, "kind": c.kind, "version": c.version, "content": c.content, "author": names(c.author_id),
                   "at": _iso(c.created_at)} for c in q(Card)],
        "jobs": [job_dict(db, j, names) for j in all_jobs],
        "evals": [{"id": v.id, "run_id": v.run_id, "job_id": v.job_id, "score": v.score, "passed": v.passed, "at": _iso(v.created_at),
                   "by": names(v.recorded_by), "side": v.recorded_side, "status": v.status,
                   "answered_by": names(v.answered_by), "answer_note": v.answer_note,
                   "can_answer": bool(p and may_answer(db, p, e, v)),
                   "current": v.terms_version == e.terms_version} for v in evals],
        "ready_to_accept": [j.id for j in all_jobs if j.status == "succeeded" and j.spec.get("base_model") == e.base_model
                            and (e.acceptance_mode == "manual" or passing_eval(db, e, j) is not None)]
        if e.status == "trained" else [],
        "accepted": {"job_id": e.accepted_job_id, "weights_sha256": e.accepted_sha256, "by": names(e.accepted_by),
                     "at": _iso(e.accepted_at), "mode": e.acceptance_mode, "note": e.acceptance_note}
        if e.accepted_job_id else None,
        "handover": [handover_dict(h, names, e, group) for h in q(Handover)],
        "history": [{"kind": h.kind, "by": names(h.actor_id), "note": h.note, "at": _iso(h.created_at)}
                    for h in q(HistoryEntry)],
        "you_can": permissions(db, e, p) if p else {},
        "as_of": utcnow().isoformat(),
    }


def _estimate(spec: dict | None) -> dict | None:
    from .training import estimate

    return estimate(spec) if spec else None
