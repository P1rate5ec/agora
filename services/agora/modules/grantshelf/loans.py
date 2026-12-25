"""Grant Shelf loans: ask, approve (the lender's client wraps the text's key to the borrower's vault key), accept the
terms, read, give back, thank. Every step locks the loan or its application, so two taps cannot both count."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import Conflict, NotFound
from agora.core.ids import new_id, utcnow
from agora.core.notify import notify

from . import service
from .models import GrantAccess, GrantApplication, GrantLoan
from .service import TERMS, aware

MAX_LOAN_DAYS = 30
REQUESTS_PER_DAY = 5
LIST_LIMIT = 200
LEND_LINK, BORROW_LINK = "/grant-shelf?tab=requests", "/grant-shelf?tab=borrowed"


def state_of(loan: GrantLoan, now: datetime | None = None) -> str:
    if loan.status != "approved":
        return loan.status
    if loan.revoked_at:
        return "revoked"
    return "expired" if aware(loan.expires_at) <= (now or utcnow()) else "active"  # type: ignore[operator]


def locked(db: Session, loan_id: str) -> GrantLoan | None:
    return db.execute(select(GrantLoan).where(GrantLoan.id == loan_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def _key_changed(db: Session, loan: GrantLoan) -> bool:
    """The borrower replaced the vault key this loan was wrapped to, so they can no longer open it."""
    if loan.status != "approved" or not loan.borrower_fingerprint:
        return False
    return service.vault().key_fingerprint(db, loan.borrower_id) != loan.borrower_fingerprint


def request_loan(db: Session, app_id: str, borrower_id: str, part: str, message: str) -> GrantLoan:
    a = service.lock_application(db, app_id)
    if a is None or not service.eligible(db, a, borrower_id) or service.get_doc(db, a.id, part) is None:
        raise NotFound("application not found")
    if service.vault().public_key(db, borrower_id) is None:
        raise Conflict("set up your vault key first: the lender's copy is locked to it")
    service.check_public_text(message)
    for x in db.execute(select(GrantLoan).where(
            GrantLoan.application_id == a.id, GrantLoan.borrower_id == borrower_id, GrantLoan.part == part,
            GrantLoan.status.in_(("requested", "approved")))).scalars():
        if x.status == "requested" or (state_of(x) == "active" and not _key_changed(db, x)):
            raise Conflict("you already have a request or loan for this")
        if state_of(x) == "active":  # locked to a key they no longer have: this request replaces it
            x.status, x.wrapped_key = "returned", None
    mod = service.lazy("moderation")
    if mod is None or not mod.allow_action(db, borrower_id, "grantshelf.request", REQUESTS_PER_DAY, 86_400):
        raise HTTPException(status_code=429, detail="too many loan requests today")
    loan = GrantLoan(application_id=a.id, lender_id=a.lender_id, borrower_id=borrower_id, part=part, message=message)
    db.add(loan)
    db.flush()
    notify(db, a.lender_id, "grantshelf.request", "Someone asked to borrow your application",
           "Open the Grant Shelf to answer.", {"loan_id": loan.id, "link": LEND_LINK})
    events.publish(db, "grantshelf.requested", {"loan_id": loan.id, "application_id": a.id})
    return loan


def _borrower_card(db: Session, borrower_id: str, lender_id: str) -> dict:
    """Pen name, and the fields and career stage the borrower lets this member see. Never the account id or name."""
    prof = service.lazy("profile")
    persona = prof.persona_for(db, borrower_id) if prof else None
    seen = (prof.visible_profile(db, borrower_id, lender_id) if prof else None) or {}
    return {"pen_name": persona["pen_name"] if persona else None, "badges": persona["badges"] if persona else [],
            "fields": seen.get("fields") or [], "career_stage": seen.get("career_stage")}


def loan_dict(db: Session, loan: GrantLoan, viewer: str) -> dict:
    a = db.get(GrantApplication, loan.application_id)
    lender = viewer == loan.lender_id
    d = {"id": loan.id, "application": service.app_meta(db, a, own=lender) if a else None, "part": loan.part,
         "state": state_of(loan), "message": loan.message, "terms_accepted": bool(loan.terms_accepted_at),
         "requested_at": aware(loan.created_at).isoformat(),  # type: ignore[union-attr]
         "expires_at": aware(loan.expires_at).isoformat() if loan.expires_at else None,  # type: ignore[union-attr]
         "thanked": loan.thanked, "watermark_id": loan.watermark_id, "key_changed": _key_changed(db, loan)}
    if not lender:
        return {**d, "terms": TERMS}
    views, last = db.execute(select(func.count(), func.max(GrantAccess.at))
                             .where(GrantAccess.loan_id == loan.id, GrantAccess.action == "view")).one()
    return {**d, "borrower": _borrower_card(db, loan.borrower_id, loan.lender_id), "thanks_note": loan.thanks_note,
            "views": views, "last_viewed_at": aware(last).isoformat() if last else None}  # type: ignore[union-attr]


def listing(db: Session, user_id: str, role: str) -> list[dict]:
    col = GrantLoan.lender_id if role == "lender" else GrantLoan.borrower_id
    rows = db.execute(select(GrantLoan).where(col == user_id).order_by(GrantLoan.created_at.desc()).limit(LIST_LIMIT)).scalars()
    return [loan_dict(db, x, user_id) for x in rows]


def borrower_key(db: Session, loan: GrantLoan) -> dict:
    """Only while the lender is deciding. The fingerprint is for display; clients compute their own from the key."""
    if loan.status != "requested":
        raise Conflict("request is not pending")
    if not service.may_reach(db, loan.lender_id, loan.borrower_id):
        raise Conflict("this member is no longer available")
    k = service.vault().key_info(db, loan.borrower_id)
    if k is None:
        raise Conflict("borrower has not registered a vault key")
    return {f: k[f] for f in ("public_key", "fingerprint", "changed_at", "recently_changed")}


def approve(db: Session, loan: GrantLoan, wrapped_key: dict, hours: int, fingerprint: str | None,
            acknowledge_key_change: bool, doc_sha256: str | None) -> GrantLoan:
    if loan.status != "requested":
        raise Conflict("request is not pending")
    v = service.vault()
    v.check_envelope(wrapped_key)
    a = db.get(GrantApplication, loan.application_id)
    if a is None or not service.eligible(db, a, loan.borrower_id):
        raise Conflict("this member can no longer borrow this application")
    doc = service.get_doc(db, a.id, loan.part)
    if doc is None or (doc_sha256 and doc_sha256.lower() != doc.sha256):
        raise Conflict("this part changed meanwhile; reload and approve again")
    loan.borrower_fingerprint = v.check_recipient(db, loan.borrower_id, fingerprint, acknowledge_key_change)
    loan.status, loan.wrapped_key, loan.doc_sha256 = "approved", wrapped_key, doc.sha256
    loan.expires_at, loan.watermark_id = utcnow() + timedelta(hours=hours), new_id("gwm")
    db.flush()
    notify(db, loan.borrower_id, "grantshelf.approved", "Your loan request was approved",
           "Accept the terms to open it. View-only, for a limited time.", {"loan_id": loan.id, "link": BORROW_LINK})
    return loan


def decline(db: Session, loan: GrantLoan) -> None:
    if loan.status != "requested":
        raise Conflict("request is not pending")
    loan.status = "declined"
    db.flush()
    if service.may_reach(db, loan.lender_id, loan.borrower_id):
        notify(db, loan.borrower_id, "grantshelf.declined", "Your loan request was declined",
               "The lender chose not to lend it this time.", {"loan_id": loan.id, "link": BORROW_LINK})


def _end(db: Session, loan: GrantLoan, status: str) -> None:
    loan.status, loan.revoked_at, loan.wrapped_key = status, utcnow(), None
    db.flush()


def revoke(db: Session, loan: GrantLoan) -> None:
    if loan.status == "revoked":
        return
    if state_of(loan) != "active":
        raise Conflict("this loan is not running")
    _end(db, loan, "revoked")


def give_back(db: Session, loan: GrantLoan) -> None:
    """The borrower takes back a request, or returns a loan before it expires."""
    if loan.status == "requested":
        return _end(db, loan, "cancelled")
    if state_of(loan) != "active":
        raise Conflict("there is nothing to give back")
    _end(db, loan, "returned")


def end_for_part(db: Session, app_id: str, part: str, requests_too: bool = False, tell: bool = True) -> None:
    """The text was replaced or taken off the shelf."""
    for loan in db.execute(select(GrantLoan).where(GrantLoan.application_id == app_id, GrantLoan.part == part,
                                                   GrantLoan.status.in_(("requested", "approved")))
                           .with_for_update()).scalars().all():
        if loan.status == "requested" and not requests_too:
            continue
        was = state_of(loan)
        _end(db, loan, "revoked")
        if tell and was in ("requested", "active") and service.may_reach(db, loan.lender_id, loan.borrower_id):
            notify(db, loan.borrower_id, "grantshelf.ended", "An application you borrowed or asked for changed",
                   "The lender replaced it or took it off the shelf.", {"loan_id": loan.id, "link": BORROW_LINK})


def end_between(db: Session, a: str, b: str) -> None:
    """A block ends requests and loans between two people for good."""
    for loan in db.execute(select(GrantLoan).where(
            GrantLoan.status.in_(("requested", "approved")),
            ((GrantLoan.lender_id == a) & (GrantLoan.borrower_id == b))
            | ((GrantLoan.lender_id == b) & (GrantLoan.borrower_id == a)))).scalars().all():
        _end(db, loan, "revoked")


def accept_terms(db: Session, loan: GrantLoan) -> None:
    if state_of(loan) != "active":
        raise Conflict("loan is not approved")
    loan.terms_accepted_at = loan.terms_accepted_at or utcnow()
    db.flush()


def log(db: Session, loan_id: str, user_id: str, action: str) -> None:
    db.add(GrantAccess(loan_id=loan_id, user_id=user_id, action=action))
    db.flush()


def _still_allowed(db: Session, loan: GrantLoan) -> bool:
    if not service.may_reach(db, loan.lender_id, loan.borrower_id):
        return False
    a = db.get(GrantApplication, loan.application_id)
    only_connections = a is not None and (a.audience or {}).get("scope") == "connections"
    return a is not None and (not only_connections or service.connected(db, loan.lender_id, loan.borrower_id))


def open_loan(db: Session, loan: GrantLoan) -> dict:
    """The ciphertext and the borrower's wrapped key. Every delivery and every refusal is logged for the lender."""
    state = state_of(loan)
    if state == "active" and not _still_allowed(db, loan):
        state = "unavailable"
    if state != "active":
        log(db, loan.id, loan.borrower_id, f"denied_{state}")
        raise PermissionError(f"loan is {state}")
    if not loan.terms_accepted_at:
        log(db, loan.id, loan.borrower_id, "denied_terms")
        raise ValueError("accept the terms first")
    doc = service.get_doc(db, loan.application_id, loan.part, content=True)
    if doc is None or (loan.doc_sha256 and loan.doc_sha256 != doc.sha256):
        raise LookupError("document withdrawn")
    log(db, loan.id, loan.borrower_id, "view")
    return {"loan_id": loan.id, "part": loan.part, "ciphertext": doc.ciphertext, "nonce": doc.nonce, "sha256": doc.sha256,
            "commit_alg": doc.commit_alg, "encrypted_meta": doc.encrypted_meta, "wrapped_key": loan.wrapped_key,
            "view_only": True, "watermark_id": loan.watermark_id, "key_changed": _key_changed(db, loan),
            "expires_at": aware(loan.expires_at).isoformat(),  # type: ignore[union-attr]
            "notice": "View-only. Render the watermark id and the viewer's name over every page; offer no copy or export. "
                      "Every opening is logged."}


def access_log(db: Session, loan: GrantLoan, limit: int = 200) -> list[dict]:
    rows = db.execute(select(GrantAccess).where(GrantAccess.loan_id == loan.id).order_by(GrantAccess.at.desc())
                      .limit(limit)).scalars().all()
    return [{"action": r.action, "at": aware(r.at).isoformat(), "watermark_id": loan.watermark_id}  # type: ignore[union-attr]
            for r in reversed(rows)]


def thank(db: Session, loan: GrantLoan, text: str) -> None:
    """A private note to the lender. Deliberately not a public assist: that would tell the borrower who the lender is,
    and tell everyone what the lender lent."""
    if not loan.terms_accepted_at:
        raise Conflict("open the loan first")
    if loan.thanked:
        raise Conflict("you already said thanks")
    if not service.may_reach(db, loan.lender_id, loan.borrower_id):
        raise Conflict("this member is no longer available")
    service.check_public_text(text)
    loan.thanked, loan.thanks_note = True, text.strip()
    db.flush()
    notify(db, loan.lender_id, "grantshelf.thanks", "A borrower said thanks",
           "Someone you lent an application to left you a note.", {"loan_id": loan.id, "link": LEND_LINK})
