"""Functions other modules may call."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import loans, service
from .models import GrantAccess, GrantApplication, GrantDoc, GrantLoan


def export_user_data(db: Session, user_id: str) -> dict:
    """Own applications (details and ciphertext as stored) and loans on either side. The other person of a loan is
    not named: neither side is told who the other is."""
    apps = db.execute(select(GrantApplication).where(GrantApplication.lender_id == user_id)).scalars().all()
    docs = db.execute(select(GrantDoc).where(GrantDoc.application_id.in_([a.id for a in apps]))).scalars().all() if apps else []
    mine = db.execute(select(GrantLoan).where(or_(
        (GrantLoan.lender_id == user_id) & GrantLoan.held.is_(False), GrantLoan.borrower_id == user_id))).scalars().all()
    log = db.execute(select(GrantAccess).where(GrantAccess.user_id == user_id)).scalars().all()

    def loan(x: GrantLoan) -> dict:
        d = {"id": x.id, "state": loans.state_of(x), "part": x.part, "watermark_id": x.watermark_id,
             "requested_at": x.created_at.isoformat()}
        if x.lender_id == user_id:
            return {**d, "role": "lender", "message_received": x.message, "thanks_received": x.thanks_note}
        return {**d, "role": "borrower", "my_message": x.message, "my_thanks": x.thanks_note,
                "wrapped_key": x.wrapped_key if loans.state_of(x) == "active" else None}

    return {"applications": [service.app_meta(db, a, own=True) for a in apps],
            "documents": [{"application_id": d.application_id, "part": d.part, "ciphertext": d.ciphertext, "nonce": d.nonce,
                           "owner_wrapped_key": d.owner_wrapped_key, "sha256": d.sha256, "commit_alg": d.commit_alg,
                           "encrypted_meta": d.encrypted_meta} for d in docs],
            "loans": [loan(x) for x in mine],
            "my_access_log": [{"loan_id": r.loan_id, "action": r.action, "at": r.at.isoformat()} for r in log]}


def delete_user_data(db: Session, user_id: str) -> None:
    """Applications, texts, loans on either side and their access logs all go."""
    ids = list(db.scalars(select(GrantApplication.id).where(GrantApplication.lender_id == user_id)))
    gone = select(GrantLoan.id).where(or_(GrantLoan.lender_id == user_id, GrantLoan.borrower_id == user_id))
    db.execute(delete(GrantAccess).where(or_(GrantAccess.user_id == user_id, GrantAccess.loan_id.in_(gone))))
    db.execute(delete(GrantLoan).where(or_(GrantLoan.lender_id == user_id, GrantLoan.borrower_id == user_id)))
    if ids:
        db.execute(delete(GrantDoc).where(GrantDoc.application_id.in_(ids)))
        db.execute(delete(GrantApplication).where(GrantApplication.id.in_(ids)))
    db.flush()


def outcomes(db: Session, days: int = 30) -> dict[str, int]:
    """Counts only: does lending happen, get read and help?"""
    since = utcnow() - timedelta(days=days)

    def n(*where) -> int:
        return int(db.execute(select(func.count()).where(*where)).scalar_one())

    return {"days": days, "applications_on_the_shelf": n(GrantApplication.status == "active"),
            "loans_requested": n(GrantLoan.created_at >= since),
            "loans_approved": n(GrantLoan.created_at >= since, GrantLoan.watermark_id.is_not(None)),
            "loans_read": int(db.execute(select(func.count(GrantAccess.loan_id.distinct())).where(
                GrantAccess.at >= since, GrantAccess.action == "view")).scalar_one()),
            "thanks_sent": n(GrantLoan.created_at >= since, GrantLoan.thanked.is_(True))}


PERIODIC_JOBS = [("grantshelf.forget_expired_keys", loans.forget_expired_keys, 3600)]
