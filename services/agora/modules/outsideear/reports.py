"""Reports about the other side, and what staff can do without knowing who anyone is.

Staff see which side was reported, the reason, the reporter's note and the messages they chose to attach. They can remove
that person from Outside Ear directly. The account behind a pen name stays sealed; an admin can open it with a written
reason, which is recorded in the staff access log. A reported adviser is also put in the general moderation queue by
account; for a reported requester that queue only gets a pointer.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import User

from . import crypto, lifecycle, timing
from . import service as s
from .conversations import conv_for, end, other_side
from .models import Bar, Conversation, EarMessage, EarReport

log = logging.getLogger("agora.outsideear")
REASONS = ("spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other")
MAX_EVIDENCE = 50


def file(db: Session, user_id: str, conv_id: str, reason: str, note: str, include_messages: bool, close_it: bool) -> dict[str, Any]:
    c, role = conv_for(db, user_id, conv_id)
    crypto.require_key()
    # `reason` was free text before; unknown words become the note under "other".
    code = reason.strip().lower()
    if code not in REASONS:
        code, note = "other", note or reason
    if not s.rate_ok(db, user_id, "report", 10, 86400):
        raise Conflict("too many reports today; contact support instead")
    side = other_side(role)
    subject = c.adviser_id if side == "adviser" else c.requester_id
    evidence = _evidence(db, c) if include_messages else None
    rep = EarReport(conversation_id=c.id, reported_role=side, reported_user_enc=_seal(c.id, subject, user_id), reason=code,
                    note_enc=crypto.enc(note.strip()[:2000]), evidence_enc=evidence)
    try:
        with db.begin_nested():
            db.add(rep)
    except IntegrityError:
        rep = db.execute(select(EarReport).where(EarReport.conversation_id == c.id, EarReport.reported_role == side)).scalar_one()
        rep.reason, rep.note_enc, rep.status, rep.resolution, rep.resolved_at = code, crypto.enc(note.strip()[:2000]), "open", "", None
        rep.evidence_enc = evidence or rep.evidence_enc
    db.flush()
    _tell_moderation(db, rep, subject if side == "adviser" else None)
    if close_it:
        end(db, c)
    return {"reported": True}


def _seal(conversation_id: str, subject: str, reporter: str) -> str:
    """The reported account, with a fingerprint of the reporter: it names nobody, but `_outsider` recognises them."""
    return crypto.enc(f"{subject} {crypto.person_tags(conversation_id, reporter)[0]}")


def _subject(rep: EarReport) -> str:
    return crypto.dec(rep.reported_user_enc).partition(" ")[0]


def _outsider(rep: EarReport, p: Principal) -> None:
    """Staff who were part of the conversation cannot use the staff side of its report, whichever side they were on."""
    subject, _, reporter = crypto.dec(rep.reported_user_enc).partition(" ")
    if p.user_id == subject or reporter in crypto.person_tags(rep.conversation_id, p.user_id):
        raise Conflict("another staff member must handle this report")


def _evidence(db: Session, c: Conversation) -> str:
    roles = {c.requester_pid: "requester", c.adviser_pid: "adviser"}
    rows = db.execute(select(EarMessage).where(EarMessage.conversation_id == c.id)
                      .order_by(EarMessage.created_at.desc()).limit(MAX_EVIDENCE)).scalars().all()
    return crypto.enc_json([{"role": roles.get(m.author_pid, "unknown"), "body": crypto.dec_or_note(m.body_enc)}
                            for m in reversed(rows)])


def _tell_moderation(db: Session, rep: EarReport, subject: str | None) -> None:
    from agora.modules.moderation import api as mod_api

    # A system report: the reporter's account is not in it, and neither are anyone's words.
    try:
        with db.begin_nested():
            mod_api.system_report(db, "other", f"outsideear_report:{rep.id}", rep.reason,
                                  "Outside Ear report. Open it under Feature queues, Outside Ear.", target_user_id=subject)
    except Exception:
        log.exception("outsideear: the general moderation queue did not take a report; it waits in the feature queue")


# ---------------------------------------------------------------- staff
def _get(db: Session, report_id: str) -> EarReport:
    rep = db.get(EarReport, report_id)
    if rep is None:
        raise NotFound(s.NOT_FOUND)
    return rep


def _summary(r: EarReport) -> dict[str, Any]:
    return {"id": r.id, "reported_role": r.reported_role, "reason": r.reason, "status": r.status, "resolution": r.resolution,
            "has_messages": r.evidence_enc is not None, "reported_on": timing.day(r.created_at)}


def queue(db: Session, status: str) -> list[dict[str, Any]]:
    rows = db.execute(select(EarReport).where(EarReport.status == status).order_by(EarReport.created_at).limit(200)).scalars()
    return [_summary(r) for r in rows]


def open_report(db: Session, p: Principal, report_id: str, reason: str, grant_id: str | None = None) -> dict[str, Any]:
    from agora.modules.staffaudit import api as staffaudit

    rep = _get(db, report_id)
    _outsider(rep, p)
    staffaudit.break_glass(db, p, "outsideear.read_report", [], ("outsideear_report", rep.id), reason, grant_id)
    messages: list[dict[str, Any]] = []
    if rep.evidence_enc:
        raw = crypto.dec_or_note(rep.evidence_enc)
        messages = json.loads(raw) if raw != crypto.UNREADABLE else [{"role": "unknown", "body": raw}]
    return {**_summary(rep), "note": crypto.dec_or_note(rep.note_enc), "messages": messages}


def resolve(db: Session, p: Principal, report_id: str, action: str) -> dict[str, Any]:
    """dismiss: nothing happens, and a removal made for this report is undone. remove: that person can no longer ask,
    advise or write here; their open conversations end and their questions close. Their name is not shown."""
    from agora.modules.staffaudit import api as staffaudit

    rep = _get(db, report_id)
    if action not in ("dismiss", "remove"):
        raise BadRequest("action must be dismiss or remove")
    _outsider(rep, p)
    subject = _subject(rep)
    bar = db.execute(select(Bar).where(Bar.user_id == subject)).scalar_one_or_none()
    if action == "remove" and db.get(User, subject) is not None:  # an account deleted since has nothing left here
        if bar is None:
            db.add(Bar(user_id=subject, report_id=rep.id))
            db.flush()
        lifecycle.stand_down(db, subject, now=True)
    elif bar is not None and bar.report_id == rep.id:
        db.delete(bar)
    rep.status, rep.resolution, rep.resolved_at = "resolved", action, utcnow()
    staffaudit.record(db, p, f"outsideear.report_{action}", [], ("outsideear_report", rep.id))
    db.flush()
    return _summary(rep)


def reveal(db: Session, p: Principal, report_id: str, reason: str, grant_id: str | None = None) -> dict[str, Any]:
    """Admins only (router): who the reported person is, for danger to life or a sanction on the whole account."""
    from agora.modules.staffaudit import api as staffaudit

    rep = _get(db, report_id)
    _outsider(rep, p)
    staffaudit.break_glass(db, p, "outsideear.open_identity", [], ("outsideear_report", rep.id), reason, grant_id)
    subject = _subject(rep)
    staffaudit.record(db, p, "outsideear.open_identity", [subject], ("outsideear_report", rep.id), reason)
    user = db.get(User, subject)
    return {"user_id": subject, "display_name": user.display_name if user else ""}
