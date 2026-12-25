"""Functions other modules may call."""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import agreements as _agreements
from . import contributions as _c
from . import credit as _credit
from .models import LedgerAgreement, LedgerAgreementVersion, LedgerContribution, LedgerReview, LedgerSignature


def log_contribution(db: Session, group_id: str, subject_id: str, user_id: str, kind: str, description: str,
                     links: list[str] | None = None, hashes: list[str] | None = None, on: date | None = None) -> dict[str, Any]:
    c = _c.log_contribution(db, group_id, subject_id, user_id, kind, description, links, hashes, on, system=True)
    return {"id": c.id, "group_id": group_id, "subject_id": c.subject_id, "kind": kind}


def contributions_for(db: Session, subject_kind: str, subject_id: str) -> list[dict[str, Any]]:
    """Ledger entries for a subject (a project / paper id). `subject_kind` is informational ("paper", "project"...).

    `status` "superseded" covers corrected entries and (with `retracted` true) entries their author took back."""
    rows = db.execute(select(LedgerContribution.group_id).where(LedgerContribution.subject_id == subject_id).distinct()).scalars()
    out: list[dict[str, Any]] = []
    for gid in rows:
        out += [{**e, "subject_kind": subject_kind} for e in _c.entries(db, gid, subject_id)]
    return out


def credit_statement(db: Session, group_id: str, subject_id: str) -> dict[str, Any]:
    return _credit.credit_statement(db, group_id, subject_id)


def authorship_order(db: Session, group_id: str) -> list[str]:
    return _agreements.authorship_order(db, group_id)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    mine = db.execute(select(LedgerContribution).where(LedgerContribution.user_id == user_id)).scalars().all()
    reviews = db.execute(select(LedgerReview).where(LedgerReview.user_id == user_id)).scalars().all()
    sigs = db.execute(select(LedgerSignature, LedgerAgreementVersion, LedgerAgreement)
                      .join(LedgerAgreementVersion, LedgerAgreementVersion.id == LedgerSignature.version_id)
                      .join(LedgerAgreement, LedgerAgreement.id == LedgerAgreementVersion.agreement_id)
                      .where(LedgerSignature.user_id == user_id)).all()
    return {
        "contributions": [{"id": c.id, "group_id": c.group_id, "subject_id": c.subject_id, "kind": c.kind,
                           "description": c.description, "links": c.links, "hashes": c.hashes, "credit_roles": c.credit_roles,
                           "corrects_id": c.corrects_id, "date": c.on.isoformat(), "logged_at": _c._utc(c.created_at)} for c in mine],
        "reviews": [{"contribution_id": r.contribution_id, "verdict": r.verdict, "note": r.note} for r in reviews],
        "signatures": [{"version_id": s.version_id, "signed_at": s.signed_at.isoformat(), "agreement_id": a.id, "title": a.title,
                        "version": v.version, "sections": v.sections, "content_sha256": s.content_sha256} for s, v, a in sigs],
    }


def delete_user_data(db: Session, user_id: str) -> int:
    """The member's free text, links and file hashes go. What stays is what the others rely on: that an entry of this
    kind and date existed, and signatures on agreements other people signed too. Both show "Former member"."""
    n = 0
    for c in db.execute(select(LedgerContribution).where(LedgerContribution.user_id == user_id)).scalars():
        c.description, c.links, c.hashes = "", [], []
        n += 1
    for r in db.execute(select(LedgerReview).where(LedgerReview.user_id == user_id)).scalars():
        r.note = ""
        n += 1
    for v in db.execute(select(LedgerAgreementVersion).where(LedgerAgreementVersion.returned.is_not(None))).scalars():
        if (v.returned or {}).get("by") == user_id:
            v.returned = {**(v.returned or {}), "reason": ""}
    for a in db.execute(select(LedgerAgreement).where(LedgerAgreement.ended_by == user_id)).scalars():
        a.end_reason = ""
    _agreements.person_left(db, user_id)
    db.flush()
    return n
