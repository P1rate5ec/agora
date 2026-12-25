"""Account export and deletion for handover data."""
from __future__ import annotations

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from . import offers
from .models import HandoverAgreement, HandoverInterview, HandoverMatch, HandoverProject, HandoverVersion


def _at(value) -> str | None:
    return value.isoformat() if value else None


def export_user_data(db: Session, user_id: str) -> dict:
    interviews = db.execute(select(HandoverInterview).where(HandoverInterview.leaver_id == user_id)).scalars().all()
    projects = db.execute(select(HandoverProject).where(HandoverProject.created_by == user_id)).scalars().all()
    agreements = db.execute(select(HandoverAgreement).where(or_(
        HandoverAgreement.finisher_id == user_id, HandoverAgreement.proposed_by == user_id))).scalars().all()
    versions = {iv.id: db.execute(select(HandoverVersion).where(HandoverVersion.interview_id == iv.id)
                                  .order_by(HandoverVersion.version)).scalars().all() for iv in interviews}
    return {
        "handovers": [{
            "group_id": iv.group_id, "status": iv.status, "answers": iv.turns, "saved_answer": iv.saved_answer,
            "ai_allowed": iv.use_ai, "draft": iv.draft,
            "versions": [{"version": v.version, "source": v.source, "text": v.text} for v in versions[iv.id]],
            "filed_document": iv.filed_text, "filed_at": _at(iv.filed_at), "started_at": _at(iv.created_at),
        } for iv in interviews],
        "listed_projects": [{"group_id": p.group_id, "title": p.title, "summary": p.summary, "skills": p.skills,
                             "credit_offered": p.credit_offered, "status": p.status,
                             "rights_confirmed_at": _at(p.rights_confirmed_at)} for p in projects],
        "offers": offers.my_offers(db, user_id),
        "credit_agreements": [{"role": "finisher" if a.finisher_id == user_id else "proposer", "terms": a.terms,
                               "agreed_at": _at(a.created_at)} for a in agreements],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    """Answers, drafts and offers go. A document the person filed stays with the group without their name, and a
    credit agreement stays as the other side's record without their id."""
    for iv in db.execute(select(HandoverInterview).where(HandoverInterview.leaver_id == user_id)).scalars().all():
        db.execute(delete(HandoverVersion).where(HandoverVersion.interview_id == iv.id))
        if iv.filed_text is None:
            db.delete(iv)
        else:
            iv.leaver_id, iv.turns, iv.draft, iv.saved_answer, iv.status = "", [], None, None, "approved"
            iv.use_ai, iv.version = False, iv.filed_version or 0
    db.execute(delete(HandoverMatch).where(HandoverMatch.user_id == user_id))
    db.execute(update(HandoverMatch).where(HandoverMatch.proposed_by == user_id).values(proposed_by=None))
    db.execute(update(HandoverAgreement).where(HandoverAgreement.finisher_id == user_id).values(finisher_id=""))
    db.execute(update(HandoverAgreement).where(HandoverAgreement.proposed_by == user_id).values(proposed_by=""))
    db.execute(update(HandoverProject).where(HandoverProject.created_by == user_id).values(created_by=""))
    db.flush()
