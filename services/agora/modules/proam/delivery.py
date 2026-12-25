"""Sent-in data: submit, accept, turn down, take back, and the credit that was promised."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import common, profiles, rules
from .models import PACredit, PARequest, PASubmission


def submit(db: Session, cid: str, user_id: str, meta: dict[str, Any], notes: str, links: list[str]) -> PASubmission:
    c, r = common.lock_claim(db, cid)
    if c.user_id != user_id:
        raise NotFound("claim not found")
    if c.status != "assigned":
        raise Conflict("the requester has not assigned this to you")
    if not common.may_reach(db, user_id, r.requester_id):
        raise Conflict("this request is no longer available to you")
    last = common.latest_submissions(db, [c.id]).get(c.id)
    if last and last.status == "submitted":
        raise Conflict("a submission is awaiting review")
    again = common.resubmit_until(last)
    if common.past(r.deadline) and (again is None or common.past(again)):
        raise Conflict("deadline passed")
    if errs := rules.check_metadata(r.data_format, meta):
        raise BadRequest("invalid metadata: " + "; ".join(errs[:10]))
    if any(not (u.startswith("https://") and len(u) < 500 and "@" not in u.split("/")[2]) for u in links):
        raise BadRequest("links must be https URLs")
    texts = [notes, *[v for v in meta.values() if isinstance(v, str)]]
    rules.clean_text(*texts)
    rules.coarse_text(notes, *links)
    common.limit(db, user_id, "submit", 60)
    s = PASubmission(claim_id=c.id, request_id=r.id, user_id=user_id, metadata_=meta, notes=notes, links=links)
    try:
        with db.begin_nested():
            db.add(s)
            db.flush()
    except IntegrityError as exc:
        raise Conflict("a submission is awaiting review") from exc
    if prof := profiles.profile_of(db, user_id):
        prof.submitted_count += 1
    db.flush()
    common.tell(db, r.requester_id, "proam.submission", r, "A hobbyist submitted data", submission_id=s.id)
    return s


def decide(db: Session, sid: str, user_id: str, accept: bool, note: str) -> PASubmission:
    """Accept (credit is given exactly as promised) or turn down (a reason is required)."""
    s, r = common.lock_submission(db, sid)
    if r.requester_id != user_id:
        raise NotFound("submission not found")
    if s.status not in ("submitted", "unreviewed"):
        raise Conflict("already decided")
    if not accept and not note.strip():
        raise BadRequest("say why it was not accepted, so they can put it right")
    # A block does not take away credit that is owed; it only stops words and notices passing between the two.
    reachable = common.may_reach(db, user_id, s.user_id)
    if reachable:
        rules.clean_text(note)
    else:
        note = ""
    c, _ = common.lock_claim(db, s.claim_id)
    s.status, s.review_note, s.decided_at = ("accepted" if accept else "rejected"), note[:500], utcnow()
    if accept:
        c.status = "accepted"
        if prof := profiles.profile_of(db, s.user_id):
            prof.accepted_count += 1
            prof.tier = rules.tier_for(prof.accepted_count)
        _credit(db, r, s)
        events.publish(db, "proam.accepted", {"request_id": r.id, "user_id": s.user_id})
    db.flush()
    if reachable:
        common.tell(db, s.user_id, "proam.decision", r, "Your submission was " + ("accepted" if accept else "not accepted"),
                    common.about(r, note), submission_id=s.id)
    return s


def withdraw_data(db: Session, sid: str, user_id: str) -> PASubmission:
    """Take back data that has not been accepted."""
    s, r = common.lock_submission(db, sid)
    if s.user_id != user_id:
        raise NotFound("submission not found")
    if s.status not in ("submitted", "unreviewed", "rejected"):
        raise Conflict("accepted work cannot be taken back here")
    s.status, s.metadata_, s.notes, s.links = "withdrawn", {}, "", []
    db.flush()
    if common.may_reach(db, user_id, r.requester_id):
        common.tell(db, r.requester_id, "proam.withdrawn", r, "A hobbyist took back what they sent")
    return s


def credit_row(db: Session, user_id: str, request_id: str) -> PACredit | None:
    return db.execute(select(PACredit).where(PACredit.user_id == user_id,
                                             PACredit.request_id == request_id)).scalar_one_or_none()


def _deliver_credit(db: Session, r: PARequest, user_id: str) -> tuple[bool, str]:
    """(done in the other module?, plain note). Never claims more than happened."""
    try:
        with db.begin_nested():
            if r.credit_type == "co_authorship":
                from agora.modules.ledger import api as ledger

                if not r.credit_group_id or not groups.is_member(db, r.credit_group_id, r.requester_id):
                    return False, "Not yet in a contribution ledger: the researcher has left that group."
                if not groups.is_member(db, r.credit_group_id, user_id):
                    return False, "Not yet in the contribution ledger: the helper has to join the researcher's group first."
                ledger.log_contribution(db, r.credit_group_id, r.id, user_id, "data",
                                        f"Pro-Am contribution to '{r.title}'", hashes=None)
                return True, "Written to the contribution ledger of the researcher's group."
            if r.credit_type == "assists":
                from agora.modules.assists import api as assists

                assists.give(db, r.requester_id, user_id, f"Gathered data for my Pro-Am request '{r.title}', which unblocked it."[:500], "proam_request", r.id)
                return True, "Sent as an Assist. It shows on the profile once accepted there."
    except Exception as exc:  # noqa: BLE001 - the other module refused or is switched off: say so and allow a retry
        detail = getattr(exc, "detail", "")
        detail = detail if isinstance(detail, str) else ""
        return False, f"Not yet recorded ({detail or 'that part of Agora is not available'}). The researcher can try again."[:300]
    if r.credit_type == "paid":
        return False, "Test payment only: see the payment draft. No money has moved."
    return False, "Listed on the record as promised."


def _credit(db: Session, r: PARequest, s: PASubmission) -> None:
    row = credit_row(db, s.user_id, r.id) or PACredit(user_id=s.user_id, request_id=r.id, title=r.title)
    row.credit_type = r.credit_type
    row.ledger_logged, row.note = _deliver_credit(db, r, s.user_id)
    db.add(row)


def retry_credit(db: Session, sid: str, user_id: str) -> PACredit:
    s, r = common.lock_submission(db, sid)
    if r.requester_id != user_id:
        raise NotFound("submission not found")
    row = credit_row(db, s.user_id, r.id) if s.status == "accepted" else None
    if row is None or row.ledger_logged or r.credit_type not in ("co_authorship", "assists"):
        raise Conflict("there is no credit waiting to be recorded")
    row.ledger_logged, row.note = _deliver_credit(db, r, s.user_id)
    db.flush()
    return row


def for_request(db: Session, r: PARequest, limit: int = 100, offset: int = 0) -> list[dict]:
    rows = db.execute(select(PASubmission).where(PASubmission.request_id == r.id)
                      .order_by(PASubmission.created_at, PASubmission.id).limit(limit).offset(offset)).scalars().all()
    ok = common.reachable_from(db, r.requester_id, [s.user_id for s in rows])
    who = common.names(db, ok)
    uids = {s.user_id for s in rows}
    credits = {c.user_id: c for c in db.execute(select(PACredit).where(PACredit.request_id == r.id,
                                                                       PACredit.user_id.in_(uids))).scalars()} if uids else {}
    out = []
    for s in rows:
        c = credits.get(s.user_id) if s.status == "accepted" else None
        out.append({"id": s.id, "claim_id": s.claim_id, "user_id": s.user_id,
                    "display_name": who.get(s.user_id, "Unavailable member"), "metadata": s.metadata_, "notes": s.notes,
                    "links": s.links, "status": s.status, "review_note": s.review_note,
                    "created_at": s.created_at.isoformat(),
                    "credit": {"recorded": c.ledger_logged, "note": c.note} if c else None})
    return out
