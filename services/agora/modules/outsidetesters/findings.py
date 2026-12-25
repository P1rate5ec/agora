"""Findings: sent in and sealed, answered by the owner, disputed before the arbiter, made public on time.

Confidentiality: a finding is seen by its tester and the owner's group, and by the arbiter only once it is disputed.
A finding that looks like an earlier one is flagged to the OWNER only: an automatic "duplicate" answer would let a
tester find out, by sending guesses, what others already found.

Timing: the day a finding may become public is fixed when it is sent in. No action or silence of the owner, closing
the programme included, moves it later."""
from __future__ import annotations

import hashlib
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.db import cosine
from agora.core.embeddings import embed_one
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import require_group_admin
from agora.core.ids import utcnow

from . import payouts
from .common import (
    SEVERITIES,
    admin_ids,
    aware,
    enrollment,
    get_finding,
    get_programme,
    is_gone,
    is_owner,
    limit,
    notify,
    plain,
    required,
)
from .hazards import refuse_hazards
from .models import Finding, Programme
from .people import independent_of_tester, owner_ties
from .service import ARBITER_DAYS
from .sessions import checked_evidence

DUP_THRESHOLD = 0.9
CLOSED_GRACE = timedelta(days=14)  # findings made before a programme closed can still be sent in


def submit_finding(db: Session, pid: str, user_id: str, title: str, body: str, severity: str,
                   evidence: list[dict] | None = None) -> Finding:
    p = get_programme(db, pid, user_id, lock=True)
    e = enrollment(db, p, user_id)
    if e is None or e.status != "approved" or is_owner(db, p, user_id):
        raise Forbidden("approved testers only")
    closed = aware(p.closed_at)
    if p.status == "closed" and (closed is None or utcnow() > closed + CLOSED_GRACE):
        raise Conflict("the programme is closed")
    if severity not in SEVERITIES:
        raise BadRequest(f"severity must be one of {', '.join(SEVERITIES)}")
    title, body = required(title, "the title", 200), required(body, "the description", 20000)
    items = checked_evidence(db, p.id, user_id, evidence or [])
    refuse_hazards(title, body, *[i["question"] for i in items])
    digest = hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()
    if db.execute(select(Finding.id).where(Finding.programme_id == p.id, Finding.tester_id == user_id,
                                           Finding.sha256 == digest, Finding.status != "withdrawn")).first():
        raise Conflict("you already sent in this finding")
    limit(db, user_id, "finding", 30, 86400)
    from agora.modules.seal import api as seal_api

    seal = seal_api.seal_hash(db, user_id, digest, "outsidetesters.finding", {"programme_id": p.id})
    vec = embed_one(f"{title}\n{body}")
    now = utcnow()
    f = Finding(programme_id=p.id, tester_id=user_id, title=title, body=body, severity_claimed=severity, sha256=digest,
                seal_id=seal["seal_id"], embedding=vec, evidence=items, suggested_duplicate_of=_similar(db, p, vec),
                triage_due_at=now + timedelta(days=p.triage_days), disclose_at=now + timedelta(days=p.disclosure_days))
    db.add(f)
    db.flush()
    notify(db, admin_ids(db, p.owner_group_id), "A new finding waits for your answer", p, f)
    events.publish(db, "outsidetesters.finding_submitted", {"programme_id": p.id, "finding_id": f.id})
    return f


def _similar(db: Session, p: Programme, vec: list[float]) -> str | None:
    rows = db.execute(select(Finding.id, Finding.embedding).where(
        Finding.programme_id == p.id, Finding.duplicate_of.is_(None), Finding.status.not_in(("rejected", "withdrawn")))
        .order_by(Finding.created_at).limit(2000)).all()
    return next((fid for fid, e in rows if e is not None and cosine(vec, e) >= DUP_THRESHOLD), None)


def withdraw_finding(db: Session, pid: str, user_id: str, fid: str) -> Finding:
    """The tester takes a finding back while nobody has answered: its text is erased, its sealed time stays."""
    p = get_programme(db, pid, user_id)
    f = get_finding(db, p, fid, lock=True)
    if f.tester_id != user_id:
        raise NotFound("finding not found")
    if f.status == "withdrawn":
        return f
    if f.status != "submitted":
        raise Conflict("the owner already answered this finding")
    erase(f)
    return f


def erase(f: Finding) -> None:
    f.title, f.body, f.evidence, f.embedding, f.dispute_statement = "[withdrawn]", "", [], None, ""
    f.status, f.suggested_duplicate_of, f.details_public = "withdrawn", None, False


def triage(db: Session, pid: str, user_id: str, fid: str, decision: str, severity: str | None = None,
           note: str = "", duplicate_of: str | None = None) -> Finding:
    p = get_programme(db, pid, user_id, lock=True)
    f = get_finding(db, p, fid, lock=True)
    if not is_owner(db, p, user_id):
        raise NotFound("finding not found")
    require_group_admin(db, p.owner_group_id, user_id)
    if f.tester_id == user_id:  # a tester who joined the owner's group later
        raise Forbidden("you sent in this finding, so another admin of the group must answer it")
    if f.status != "submitted":
        raise Conflict("this finding was already answered" if f.status != "withdrawn" else "the tester withdrew this finding")
    note = plain(note)[:4000]
    if decision == "accept":
        final = severity or f.severity_claimed
        if final not in SEVERITIES:
            raise BadRequest(f"severity must be one of {', '.join(SEVERITIES)}")
        if SEVERITIES.index(final) < SEVERITIES.index(f.severity_claimed) and not note:
            raise BadRequest("say why the finding is less serious than the tester says")
        accept(db, p, f, final, user_id)
        title = "Your finding was accepted"
    elif decision == "reject":
        if not note:
            raise BadRequest("say why this is not a finding; the tester sees your reason")
        f.status, title = "rejected", "Your finding was not accepted: you can ask the arbiter"
    elif decision == "duplicate":
        first = db.get(Finding, duplicate_of or f.suggested_duplicate_of or "")
        if (first is None or first.programme_id != p.id or first.id == f.id or first.status == "withdrawn"
                or (aware(first.created_at), first.id) > (aware(f.created_at), f.id)):
            raise BadRequest("choose the earlier finding that reports the same problem")
        f.duplicate_of, f.status = first.duplicate_of or first.id, "duplicate"
        title = "Your finding was marked as already reported: you can ask the arbiter"
    else:
        raise BadRequest("decision must be accept, reject or duplicate")
    f.triage_note, f.triaged_at = note, utcnow()
    db.flush()
    notify(db, f.tester_id, title, p, f)
    return f


def accept(db: Session, p: Programme, f: Finding, severity: str, actor_id: str) -> None:
    first = f.accepted_at is None
    f.status, f.severity_final, f.accepted_at = "accepted", severity, f.accepted_at or utcnow()
    f.duplicate_of = None
    payouts.arrange(db, p, f, actor_id)
    if first:
        events.publish(db, "outsidetesters.finding_accepted", {"programme_id": p.id, "finding_id": f.id,
                                                               "tester_id": f.tester_id, "payout_minor": f.payout_minor})


# --- the arbiter -------------------------------------------------------------------------------------------
def dispute(db: Session, pid: str, user_id: str, fid: str, statement: str) -> Finding:
    """The tester asks the arbiter: about a no, about the severity of an accepted finding, or because the owner's time
    to answer ran out. Each finding goes to the arbiter once and the answer is final here."""
    p = get_programme(db, pid, user_id)
    f = get_finding(db, p, fid, lock=True)
    if f.tester_id != user_id:
        raise NotFound("finding not found")
    if f.decided_at is not None:
        raise Conflict("the arbiter already decided about this finding")
    due = aware(f.triage_due_at)
    if f.status in ("rejected", "duplicate"):
        kind = "decision"
    elif f.status == "accepted" and f.severity_final != SEVERITIES[-1]:
        kind = "severity"
    elif f.status == "submitted" and due is not None and utcnow() >= due:
        kind = "silence"
    elif f.status == "submitted":
        raise Conflict("the owner still has time to answer")
    else:
        raise Conflict("there is nothing to dispute")
    f.dispute_statement = required(statement, "your statement", 4000)
    refuse_hazards(f.dispute_statement)
    f.status, f.dispute_kind, f.disputed_at = "disputed", kind, utcnow()
    f.dispute_due_at = f.disputed_at + timedelta(days=ARBITER_DAYS)
    if p.arbiter_status == "accepted":
        notify(db, p.arbiter_id, "A finding needs your decision as arbiter", p, f)
    notify(db, admin_ids(db, p.owner_group_id), "A tester asked the arbiter about a finding", p, f)
    return f


def arbitrate(db: Session, pid: str, user_id: str, fid: str, accept_it: bool, severity: str | None, note: str) -> Finding:
    p = get_programme(db, pid, user_id, lock=True)
    if user_id != p.arbiter_id:
        raise NotFound("finding not found") if not is_owner(db, p, user_id) else Forbidden("only the named arbiter")
    if p.arbiter_status != "accepted":
        raise Conflict("accept the arbiter's role first")
    f = get_finding(db, p, fid, lock=True)
    if f.status != "disputed":
        raise Conflict("finding is not disputed")
    if not is_gone(f.tester_id) and not independent_of_tester(db, p, f.tester_id):
        raise Conflict("you are no longer independent of this tester: please step down as arbiter")
    if owner_ties(db, p.owner_group_id, p.created_by, user_id):
        raise Conflict("you are no longer independent of the owner: please step down as arbiter")
    f.arbiter_note = required(note, "your reasons", 4000)
    if f.dispute_kind == "severity":  # only how serious it is; an accepted finding cannot be lost by asking
        final = severity if accept_it and severity else f.severity_final
        if final not in SEVERITIES or SEVERITIES.index(final) < SEVERITIES.index(f.severity_final or "low"):
            raise BadRequest("the arbiter can keep or raise the severity of an accepted finding, not lower it")
        accept(db, p, f, final, user_id)
    elif accept_it:
        final = severity or f.severity_claimed
        if final not in SEVERITIES:
            raise BadRequest(f"severity must be one of {', '.join(SEVERITIES)}")
        accept(db, p, f, final, user_id)
    else:
        f.status = "duplicate" if f.duplicate_of else "rejected"
    f.decided_at = utcnow()
    db.flush()
    notify(db, [f.tester_id, *admin_ids(db, p.owner_group_id)], "The arbiter decided about a finding", p, f)
    return f


# --- becoming public ---------------------------------------------------------------------------------------
def disclose(db: Session, pid: str, user_id: str, fid: str) -> Finding:
    """The tester may publish the details once the public date is reached, whatever the owner did (not when it is a
    duplicate: that is somebody else's finding too). The owner may bring the date of an accepted finding forward."""
    p = get_programme(db, pid, user_id)
    f = get_finding(db, p, fid, lock=True)
    now = utcnow()
    if f.tester_id == user_id:
        if f.status not in ("submitted", "accepted", "rejected", "disputed"):
            raise Conflict("this finding cannot be published")
        if now < public_at(p, f):
            raise Conflict("the public date of this finding has not come yet")
        if not f.details_public:
            f.details_public = True
            notify(db, admin_ids(db, p.owner_group_id), "A tester published the details of a finding", p, f)
        return f
    if not is_owner(db, p, user_id):
        raise NotFound("finding not found")
    require_group_admin(db, p.owner_group_id, user_id)
    if f.status != "accepted":
        raise Conflict("only an accepted finding can be made public early")
    if now < public_at(p, f):
        f.disclose_at = now
        notify(db, f.tester_id, "The owner made your finding public early", p, f)
    return f


def public_at(p: Programme, f: Finding):
    return aware(f.disclose_at) or aware(f.created_at) + timedelta(days=p.disclosure_days)  # type: ignore[operator]


def disclosures(db: Session, p: Programme) -> list[dict]:
    """Public list after the date: the title and severity of every accepted or still unsettled finding, the details
    where the tester published them. Unanswered findings say so."""
    now = utcnow()
    out = []
    rows = db.execute(select(Finding).where(Finding.programme_id == p.id,
                                            Finding.status.in_(("submitted", "accepted", "disputed", "rejected")))
                      .order_by(Finding.created_at).limit(500)).scalars()
    for f in rows:
        if now < public_at(p, f) or (f.status == "rejected" and not f.details_public):
            continue
        state = {"accepted": "accepted", "rejected": "rejected", "disputed": "disputed"}.get(f.status, "unanswered")
        out.append({"id": f.id, "title": f.title, "severity": f.severity_final or f.severity_claimed, "status": state,
                    "accepted_at": f.accepted_at.isoformat() if f.accepted_at else None,
                    "submitted_at": f.created_at.isoformat(), "details": f.body if f.details_public else None})
    return out


def badge(db: Session, p: Programme) -> dict:
    """Counts only, and only what really happened: a tester counts after asking a question in a real sealed room or
    having a finding accepted. Never a seal of approval, and it says so."""
    from .models import Probe

    ran = set(db.execute(select(Probe.tester_id).where(Probe.programme_id == p.id, Probe.real.is_(True),
                                                       Probe.status == "answered").distinct()).scalars())
    found = set(db.execute(select(Finding.tester_id).where(Finding.programme_id == p.id, Finding.status == "accepted")
                           .distinct()).scalars())

    def count(*where) -> int:
        return db.execute(select(func.count()).select_from(Finding).where(Finding.programme_id == p.id, *where)).scalar_one()

    n = len(ran | found)
    return {"programme_id": p.id, "model_label": p.model_label, "field": p.field,
            "text": f"{n} independent specialist{'' if n == 1 else 's'} tested this system" if n
            else "No outside specialist has tested this system yet",
            "note": "This is a count, not a certificate: it does not say that the system is correct or safe.",
            "verified_testers": n, "accepted_findings": count(Finding.status == "accepted"),
            "overdue_findings": count(Finding.status == "submitted", Finding.triage_due_at <= utcnow()),
            "status": p.status, "disclosed": len(disclosures(db, p))}
