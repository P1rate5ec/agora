"""What each person is shown. Rows never appear here before release, except to the lab that entered them."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import Conflict, Forbidden, NotFound

from .common import (
    GONE,
    OPEN,
    active,
    aware,
    display_names,
    invite_of,
    lab_for,
    labs_of,
    past_deadline,
    submission_of,
)
from .models import MHLab, MHStudy
from .release import NO_DRAFT, readiness
from .terms import DISCLAIMER, terms_of, unique_labels

PROBLEMS = {
    "protocol_seal": "The protocol has no independent timestamp yet. Its fingerprint is stored here.",
    "seal": "A lab's data has no independent timestamp yet. Its fingerprint is stored here.",
    "credit": "Credit could not be written to a contribution ledger. Check the person is still in the group.",
    "draft": "The draft paper could not be started. Check you are still in your group and publishing is available.",
    NO_DRAFT: "No draft paper was started, because the study names no group of yours.",
}


def _iso(d: datetime | None) -> str | None:
    return aware(d).isoformat() if d else None


def summary(s: MHStudy, places: int, proposer: str = "") -> dict:
    return {"id": s.id, "title": s.title, "summary": s.summary, "status": s.status, "deadline": _iso(s.deadline),
            "target_labs": s.target_labs, "min_labs": s.min_labs, "labs_signed": places, "proposer_name": proposer,
            "required_methods": s.required_methods, "ethics_required": s.ethics_required}


def study_view(db: Session, s: MHStudy, user_id: str | None = None) -> dict:
    labs = labs_of(db, s.id)
    proposer = display_names(db, {s.proposer_id}).get(s.proposer_id, "Account deleted")
    d = {**summary(s, len(active(labs)), proposer), "protocol": s.protocol, "materials": s.materials,
         "data_schema": s.data_schema, "authorship_rule": s.authorship_rule, "authorship_terms": s.authorship_terms,
         "terms": terms_of(s), "terms_hash": s.terms_hash, "protocol_version": s.protocol_version,
         "protocol_hash": s.protocol_hash, "seal_id": s.seal_id, "proposer_id": s.proposer_id,
         "disclaimer": DISCLAIMER, "past_deadline": past_deadline(s), "cancelled_reason": s.cancelled_reason}
    if user_id is None:
        return d
    if s.proposer_id == user_id:
        ok, why = readiness(db, s, labs)
        d["you"] = {"role": "proposer"}
        d.update(group_id=s.group_id, manuscript_id=s.manuscript_id, release_ready=ok, release_reason=why,
                 problems=[{"code": c, "text": PROBLEMS.get(c.partition(":")[0], c)} for c in s.problems or []])
        return d
    lab = lab_for(db, s, user_id, labs)
    if lab is None:
        inv = invite_of(db, s.id, user_id)
        d["you"] = {"role": "invited" if inv and inv.status == "invited" else "visitor"}
        return d
    member = groups.membership(db, lab.group_id, user_id)
    signer = lab.rep_user_id == user_id and member is not None
    needs_signer = lab.status == "accepted" and not groups.is_member(db, lab.group_id, lab.rep_user_id)
    ok, why = readiness(db, s, labs)
    d["you"] = {"role": "lab", "lab_id": lab.id, "lab_name": lab.lab_name, "group_id": lab.group_id,
                "status": lab.status, "signer": signer, "needs_signer": needs_signer,
                "can_withdraw": lab.status == "accepted" and member is not None and (signer or member.role == "admin"),
                "ethics_status": lab.ethics_status, "ethics_ref": lab.ethics_ref,
                "in_results": s.status == "released" and lab.id in (s.pooled or {}).get("lab_ids", [])}
    if d["you"]["in_results"]:
        d["manuscript_id"] = s.manuscript_id
    d.update(release_ready=ok, release_reason=why)
    return d


def _participant(db: Session, s: MHStudy, user_id: str) -> None:
    if s.proposer_id != user_id and lab_for(db, s, user_id) is None:
        raise NotFound("study not found")


def lab_list(db: Session, s: MHStudy, user_id: str) -> list[dict]:
    """Who signed and where each lab stands. No data."""
    _participant(db, s, user_id)
    labs = labs_of(db, s.id)
    mine = lab_for(db, s, user_id, labs)
    labels = unique_labels([(x.id, x.lab_name) for x in labs])
    names = display_names(db, {x.rep_user_id for x in labs})
    out = []
    for x in labs:
        full = s.proposer_id == user_id or (mine is not None and mine.id == x.id)
        status = "missed" if x.status == "accepted" and s.status == "released" else x.status
        out.append({"lab_id": x.id, "lab_name": labels[x.id], "status": status, "signed_at": _iso(x.signed_at),
                    "signer_name": names.get(x.rep_user_id, "Account deleted"), "ethics_status": x.ethics_status,
                    "ethics_ref": x.ethics_ref if full else "",
                    "dropped_reason": x.dropped_reason if full else "",
                    "needs_signer": s.status in OPEN and x.status == "accepted"
                    and not groups.is_member(db, x.group_id, x.rep_user_id)})
    return out


def progress(db: Session, s: MHStudy, user_id: str) -> dict:
    _participant(db, s, user_id)
    labs = labs_of(db, s.id)
    ok, why = readiness(db, s, labs)
    count = {k: sum(1 for x in labs if x.status == k) for k in ("submitted", "dropped")}
    return {"signed": len(labs), **count, "needed": s.min_labs, "places": s.target_labs, "release_ready": ok, "reason": why}


def my_submission(db: Session, s: MHStudy, user_id: str) -> dict:
    lab: MHLab | None = lab_for(db, s, user_id)
    sub = submission_of(db, lab.id) if lab else None
    if lab is None or sub is None or not groups.is_member(db, lab.group_id, user_id):
        raise NotFound("no submission")
    show_rows = lab.rep_user_id == user_id or s.status == "released"
    return {"submission_id": sub.id, "sha256": sub.sha256, "seal_id": sub.seal_id, "late": sub.late,
            "submitted_at": _iso(sub.submitted_at), "rows": sub.rows if show_rows else None,
            "deviations": sub.deviations}


def results(db: Session, s: MHStudy, user_id: str) -> dict:
    """For the proposer and the labs whose data is in them. Call after any lazy release."""
    _participant(db, s, user_id)
    if s.status == "cancelled":
        raise Conflict("the study was cancelled; sealed data is never pooled")
    if s.status != "released":
        raise Forbidden("results stay blinded until the deadline or until all labs are in")
    pooled = dict(s.pooled or {})
    if s.proposer_id != user_id:
        lab = lab_for(db, s, user_id)
        if lab is None or lab.id not in pooled.get("lab_ids", []):
            raise Forbidden("only the labs whose data is in the pooled results can see them")
    people = [*pooled.get("authors", []), *pooled.get("acknowledged", [])]
    names = display_names(db, {p["user_id"] for p in people if p["user_id"] != GONE})
    for key in ("authors", "acknowledged"):
        pooled[key] = [{**p, "name": names.get(p["user_id"], "Account deleted")} for p in pooled.get(key, [])]
    return {"pooled": pooled, "released_at": _iso(s.released_at), "manuscript_id": s.manuscript_id}
