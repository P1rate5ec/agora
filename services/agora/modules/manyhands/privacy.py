"""Export and erasure of one person's Many Hands data."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .common import GONE, OPEN, active, labs_of, submission_of, tell
from .models import MHInvite, MHLab, MHProtocolVersion, MHStudy


def export_for(db: Session, user_id: str) -> dict:
    studies = db.scalars(select(MHStudy).where(MHStudy.proposer_id == user_id)).all()
    labs = db.scalars(select(MHLab).where(MHLab.rep_user_id == user_id)).all()
    inv = db.scalars(select(MHInvite).where(MHInvite.user_id == user_id)).all()
    subs = [submission_of(db, lab.id) for lab in labs]
    return {
        "studies": [{"id": s.id, "title": s.title, "status": s.status, "summary": s.summary, "protocol": s.protocol,
                     "data_schema": s.data_schema, "authorship_terms": s.authorship_terms} for s in studies],
        "labs": [{"id": x.id, "study_id": x.study_id, "group_id": x.group_id, "signed_at": x.signed_at.isoformat(),
                  "signed_name": x.signed_name, "status": x.status, "ethics_status": x.ethics_status,
                  "ethics_ref": x.ethics_ref, "dropped_reason": x.dropped_reason} for x in labs],
        "submissions": [{"id": x.id, "study_id": x.study_id, "sha256": x.sha256, "late": x.late,
                         "deviations": x.deviations, "rows": x.rows} for x in subs if x],
        "invites": [{"study_id": i.study_id, "status": i.status} for i in inv],
    }


def delete_for(db: Session, user_id: str) -> None:
    """Invitations and names go. Drafts are deleted; running studies are cancelled; released results and returned
    data are kept without the person's identity."""
    for i in db.scalars(select(MHInvite).where(MHInvite.user_id == user_id)):
        db.delete(i)
    for lab in db.scalars(select(MHLab).where(MHLab.rep_user_id == user_id)).all():
        s = db.get(MHStudy, lab.study_id)
        if s is not None and s.status in OPEN and lab.status == "accepted":
            lab.status, lab.dropped_reason = "dropped", ""
            tell(db, s.proposer_id, "lab_dropped", "A lab dropped out", s)
        lab.rep_user_id, lab.signed_name, lab.ethics_ref = GONE, "", ""
    mine = db.scalars(select(MHStudy).where(MHStudy.proposer_id == user_id)).all()
    for s in mine:
        if s.status == "draft":
            db.delete(s)
            continue
        if s.status in OPEN:
            s.status, s.cancelled_reason = "cancelled", ""
            for lab in active(labs_of(db, s.id)):
                tell(db, lab.rep_user_id, "cancelled", "A study you signed up to was cancelled", s)
            for v in db.scalars(select(MHProtocolVersion).where(MHProtocolVersion.study_id == s.id)):
                v.snapshot = {}
        s.proposer_id, s.group_id = GONE, None
    _scrub_authors(db, user_id)
    db.flush()


def _scrub_authors(db: Session, user_id: str) -> None:
    q = select(MHStudy).where(MHStudy.status == "released")
    for s in db.scalars(q):
        pooled = dict(s.pooled or {})
        changed = False
        for key in ("authors", "acknowledged"):
            people = pooled.get(key) or []
            if any(p.get("user_id") == user_id for p in people):
                pooled[key] = [{**p, "user_id": GONE} if p.get("user_id") == user_id else p for p in people]
                changed = True
        if changed:
            s.pooled = pooled
