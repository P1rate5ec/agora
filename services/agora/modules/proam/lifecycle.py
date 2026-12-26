"""Deadlines, a researcher who goes quiet, export and account deletion."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import board, common, profiles
from .models import PAClaim, PACredit, PAProfile, PARequest, PASubmission

REMIND_DAYS = (7, 14)  # reminders to the researcher about unchecked data
GIVE_UP_DAYS = 30  # then it counts as never reviewed (it can still be accepted)
OFFER_DAYS = 30  # an unanswered offer lapses


def tick(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Worker job. Safe to run twice: every step looks at the current state."""
    now = now or utcnow()
    out = {"expired": 0, "lapsed": 0, "reminded": 0, "unreviewed": 0}
    due = db.execute(select(PARequest.id).where(PARequest.status == "open", PARequest.deadline.is_not(None),
                                                PARequest.deadline < now).limit(500)).scalars().all()
    for rid in due:
        r = common.lock_request(db, rid)
        if r.status == "open" and common.past(r.deadline, now):
            r.status = "expired"
            common.tell(db, r.requester_id, "proam.expired", r, "Your request passed its deadline")
            out["expired"] += 1
    out["lapsed"] = _lapse(db, now)
    _quiet(db, now, out)
    db.flush()
    return out


def _lapse(db: Session, now: datetime) -> int:
    n = 0
    rows = db.execute(select(PAClaim, PARequest).join(PARequest, PARequest.id == PAClaim.request_id)
                      .where(PAClaim.status.in_(("pending", "assigned")))).all()
    last = common.latest_submissions(db, [c.id for c, _ in rows])
    for c, r in rows:
        s = last.get(c.id)
        if s and s.status == "submitted":
            continue
        again = common.resubmit_until(s)
        over = r.status != "open" or common.past(r.deadline, now)
        stale = c.status == "pending" and common.aware(c.created_at) < now - timedelta(days=OFFER_DAYS)  # type: ignore[operator]
        if r.status == "pending_review":  # held for review, not over
            over = common.past(r.deadline, now)
        if (over and not (c.status == "assigned" and again and not common.past(again, now))) or stale:
            c.status = "expired"
            common.tell(db, c.user_id, "proam.ended", r, "Your offer has lapsed", claim_id=c.id)
            n += 1
    return n


def _quiet(db: Session, now: datetime, out: dict[str, int]) -> None:
    ids = db.execute(select(PASubmission.id).where(
        PASubmission.status == "submitted", PASubmission.created_at < now - timedelta(days=REMIND_DAYS[0]))
        .order_by(PASubmission.created_at).limit(500)).scalars().all()
    for sid in ids:
        s, r = common.lock_submission(db, sid)
        if s.status != "submitted":
            continue
        age = now - common.aware(s.created_at)  # type: ignore[operator]
        if age >= timedelta(days=GIVE_UP_DAYS):
            _never_reviewed(db, s, r)
            out["unreviewed"] += 1
            continue
        due = sum(age >= timedelta(days=d) for d in REMIND_DAYS)
        if due > s.reminders:
            s.reminders = due
            common.tell(db, r.requester_id, "proam.reminder", r, "Data is still waiting for your answer",
                        submission_id=s.id)
            if due == len(REMIND_DAYS):
                common.tell(db, s.user_id, "proam.waiting", r, "The researcher has not answered yet",
                            f"They have been reminded. You can take your data back if you prefer: {r.title}"[:200])
            out["reminded"] += 1


def _never_reviewed(db: Session, s: PASubmission, r: PARequest) -> None:
    s.status = "unreviewed"
    c = db.get(PAClaim, s.claim_id)
    if c and c.status == "assigned":
        c.status = "expired"
    if not db.execute(select(PACredit.id).where(PACredit.user_id == s.user_id, PACredit.request_id == r.id)).first():
        db.add(PACredit(user_id=s.user_id, request_id=r.id, title=r.title, credit_type="unreviewed",
                        note="You sent data and the researcher never answered. This is not the promised credit."))
    common.tell(db, s.user_id, "proam.unreviewed", r, "Your data was never reviewed", submission_id=s.id)
    common.tell(db, r.requester_id, "proam.unreviewed", r, "Data you never answered was set aside",
                "You can still accept it and give the credit you promised.", submission_id=s.id)


def export_for(db: Session, user_id: str) -> dict:
    prof = profiles.profile_of(db, user_id)
    reqs = db.execute(select(PARequest).where(PARequest.requester_id == user_id)).scalars().all()
    claims = db.execute(select(PAClaim).where(PAClaim.user_id == user_id)).scalars().all()
    subs = db.execute(select(PASubmission).where(PASubmission.user_id == user_id)).scalars().all()
    credits = db.execute(select(PACredit).where(PACredit.user_id == user_id)).scalars().all()
    return {
        "profile": profiles.profile_view(db, prof) if prof else None,
        "requests": board.views(db, list(reqs), user_id, owner=True),
        "claims": [{"id": c.id, "request_id": c.request_id, "status": c.status, "note": c.note,
                    "escrow_deal_id": c.escrow_deal_id} for c in claims],
        "submissions": [{"id": s.id, "request_id": s.request_id, "metadata": s.metadata_, "notes": s.notes,
                         "links": s.links, "status": s.status, "review_note": s.review_note} for s in subs],
        "credits": [{"title": c.title, "credit_type": c.credit_type, "note": c.note} for c in credits],
    }


def delete_for(db: Session, user_id: str) -> None:
    """Remove the person. Data a researcher already accepted stays with their study, without a name, note or link."""
    for r in db.execute(select(PARequest).where(PARequest.requester_id == user_id)).scalars():
        board.end_claims(db, r, "declined", "cancelled", "A request you offered to help with was closed")
        r.status, r.requester_id, r.specs, r.safety_notes, r.review_note = "closed", "deleted", "", "", ""
        for s in db.execute(select(PASubmission).where(PASubmission.request_id == r.id,
                                                       PASubmission.status == "submitted")).scalars():
            _never_reviewed(db, s, r)
    for r in db.execute(select(PARequest).where(PARequest.reviewed_by == user_id)).scalars():
        r.reviewed_by = "deleted"
    for prof in db.execute(select(PAProfile).where(PAProfile.user_id == user_id)).scalars():
        db.delete(prof)
    for c in db.execute(select(PAClaim).where(PAClaim.user_id == user_id)).scalars():
        if c.status in ("pending", "assigned"):
            c.status = "withdrawn"
        c.user_id, c.note = "deleted", ""
    for s in db.execute(select(PASubmission).where(PASubmission.user_id == user_id)).scalars():
        if s.status != "accepted":
            s.status, s.metadata_ = "withdrawn", {}
        s.user_id, s.notes, s.links = "deleted", "", []
    for cr in db.execute(select(PACredit).where(PACredit.user_id == user_id)).scalars():
        db.delete(cr)
    db.flush()
