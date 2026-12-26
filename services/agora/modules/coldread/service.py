"""The author's side: submitting, the readings side by side, thanks, closing; upkeep and data rights.
Readers are found in readers.py, read in reading.py; AI is in ai.py."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from .models import CRAssignment, CRReading, CRSubmission, CRVolunteer
from .readers import WAITING, fields_of, lock_sub, match_readers, max_opens, shut
from .reading import ANSWER_DEADLINE_MINUTES, INVITE_TTL_DAYS, aware, file_report, opens_left
from .words import MAX_MISSED, echo, key_terms

MAX_SUBMISSIONS_PER_DAY = 3
OPEN_DAYS = 14  # after this no more readers are asked
MIN_ABSTRACT, MAX_ABSTRACT = 200, 4000
THANKS = ("Read my unpublished abstract cold in 60 seconds and wrote down what they understood; "
          "their answers showed me which sentences needed rewriting.")


def reads_given(db: Session, user_id: str) -> int:
    return db.scalar(select(func.count()).select_from(CRAssignment).where(
        CRAssignment.reader_id == user_id, CRAssignment.status == "answered")) or 0


def readers_for(given: int) -> int:
    return min(5, 2 + given)  # give three, get five


def me(db: Session, user_id: str) -> dict[str, Any]:
    from .ai import ai_ready, opted_in

    given = reads_given(db, user_id)
    helpful = db.scalar(select(func.count()).select_from(CRAssignment).where(
        CRAssignment.reader_id == user_id, CRAssignment.helpful.is_(True))) or 0
    volunteer = db.scalar(select(CRVolunteer.active).where(CRVolunteer.user_id == user_id))
    return {"volunteer": bool(volunteer), "reads_given": given, "helpful_reads": helpful, "readers_next": readers_for(given),
            "reads_left_today": opens_left(db, user_id), "ai_ready": ai_ready(), "ai_opted_in": opted_in(db, user_id)}


def volunteer(db: Session, user_id: str, active: bool = True) -> dict[str, Any]:
    row = db.execute(select(CRVolunteer).where(CRVolunteer.user_id == user_id)).scalar_one_or_none()
    if row is None:
        try:
            with db.begin_nested():
                row = CRVolunteer(user_id=user_id, active=active)
                db.add(row)
                db.flush()
        except IntegrityError:  # pressed twice at once
            row = db.execute(select(CRVolunteer).where(CRVolunteer.user_id == user_id)).scalar_one()
    row.active = active
    if not active:  # invitations not opened yet go to someone else (the hourly job refills)
        db.execute(update(CRAssignment).where(CRAssignment.reader_id == user_id, CRAssignment.status == "invited").values(status="declined"))
    db.flush()
    return {"user_id": user_id, "active": active}


# ------------------------------------------------------------------ submitting
def submit(db: Session, author_id: str, abstract: str, title: str = "", target: str = "anyone",
           target_field: str = "") -> dict[str, Any]:
    from agora.modules.moderation import api as mod

    abstract, title, target_field = abstract.strip(), title.strip(), target_field.strip()
    if not MIN_ABSTRACT <= len(abstract) <= MAX_ABSTRACT:
        raise BadRequest(f"the abstract must be {MIN_ABSTRACT} to {MAX_ABSTRACT} characters")
    if target not in ("anyone", "outside_field", "field"):
        raise BadRequest("choose who should read it")
    if target == "field" and not target_field:
        raise BadRequest("name the field your reader should come from")
    if target == "outside_field" and not fields_of(db, author_id):
        raise BadRequest("add your own field to your profile first, so we can find someone outside it")
    if not mod.check_text(f"{title}\n{abstract}")[0]:
        raise BadRequest("the text was not accepted by the content filter")
    # Counted apart from the rows, so deleting a submission does not earn another round of invitations.
    if not mod.allow_action(db, author_id, "coldread.submit", MAX_SUBMISSIONS_PER_DAY, 86400):
        raise HTTPException(429, "you can submit three abstracts a day; please try again tomorrow")
    digest = hashlib.sha256(json.dumps({"title": title, "abstract": abstract}, sort_keys=True).encode()).hexdigest()
    sub = CRSubmission(author_id=author_id, title=title, abstract=abstract, abstract_hash=digest, target=target,
                       seal_id=_seal(db, author_id, digest), target_field=target_field if target == "field" else "",
                       readers_wanted=readers_for(reads_given(db, author_id)))
    db.add(sub)
    db.flush()
    invited = match_readers(db, sub.id)
    return author_view(db, sub.id, author_id) | {"invited": invited}


def _seal(db: Session, author_id: str, digest: str) -> str | None:
    """A priority timestamp BEFORE any stranger sees the text; without the seal module, none. A seal cannot be deleted,
    so it holds the fingerprint only: the title would outlive the abstract."""
    try:
        from agora.modules.seal import api as seal_api

        with db.begin_nested():
            return seal_api.seal_hash(db, author_id, digest, "coldread_abstract", {})["seal_id"]
    except Exception:  # noqa: BLE001 - optional: the screen says "sealed" only when there is one
        return None


def own_sub(db: Session, sub_id: str, user_id: str) -> CRSubmission:
    s = db.get(CRSubmission, sub_id)
    if s is None or s.author_id != user_id:
        raise NotFound("submission not found")
    return s


def my_submissions(db: Session, user_id: str, limit: int, offset: int) -> dict[str, Any]:
    subs = list(db.scalars(select(CRSubmission).where(CRSubmission.author_id == user_id)
                           .order_by(CRSubmission.created_at.desc(), CRSubmission.id).limit(limit + 1).offset(offset)))
    more, subs = len(subs) > limit, subs[:limit]
    ids = [s.id for s in subs]
    hidden = select(CRAssignment.id).where(CRAssignment.status == "reported")
    counts = dict(db.execute(select(CRReading.submission_id, func.count()).where(CRReading.submission_id.in_(ids), CRReading.ai.is_(False),
                                    CRReading.assignment_id.not_in(hidden)).group_by(CRReading.submission_id)).all()) if ids else {}
    return {"items": [{"id": s.id, "title": s.title, "status": s.status, "readers_wanted": s.readers_wanted,
                       "readings": counts.get(s.id, 0), "created_at": aware(s.created_at).isoformat()} for s in subs], "more": more}


# ------------------------------------------------------------------ the readings side by side
def author_view(db: Session, sub_id: str, user_id: str) -> dict[str, Any]:
    s = own_sub(db, sub_id, user_id)
    asg = {a.id: a for a in db.scalars(select(CRAssignment).where(CRAssignment.submission_id == s.id))}
    rows = [r for r in db.scalars(select(CRReading).where(CRReading.submission_id == s.id).order_by(CRReading.created_at, CRReading.id))
            if r.assignment_id not in asg or asg[r.assignment_id].status != "reported"]
    terms = key_terms(s.abstract)
    readings, missed_by_all = [], list(terms)
    for r in rows:
        a = asg.get(r.assignment_id or "")
        got, missed = echo(terms, r.understood)
        missed_by_all = [t for t in missed_by_all if t in missed]
        readings.append({"id": r.id, "label": "AI reader (not a person)" if r.ai else r.label, "ai": r.ai, "understood": r.understood,
                         "helpful": a.helpful if a else None, "can_thank_by_name": bool(a and a.thanks_ok and a.reader_id and release.is_running("assists")),
                         "terms_used": got, "terms_missed": missed})
    return {"id": s.id, "title": s.title, "abstract": s.abstract, "target": s.target, "target_field": s.target_field, "status": s.status,
            "abstract_hash": s.abstract_hash, "seal_id": s.seal_id, "readers_wanted": s.readers_wanted,
            "opened_by": sum(1 for a in asg.values() if a.opened_at is not None), "max_opens": max_opens(s),
            "pending_readers": sum(1 for a in asg.values() if a.status in (*WAITING, "opened")),
            "created_at": aware(s.created_at).isoformat(), "open_until": (aware(s.created_at) + timedelta(days=OPEN_DAYS)).isoformat(),
            "readings": readings, "terms_missed_by_all": missed_by_all[:MAX_MISSED] if readings else [],
            "comparison": s.comparison, "comparison_by": s.comparison_by,
            "note": "Only you see these readings, and you do not see who wrote them."}


def _reading(db: Session, reading_id: str, author_id: str) -> tuple[CRReading, CRSubmission, CRAssignment]:
    r = db.get(CRReading, reading_id)
    s = db.get(CRSubmission, r.submission_id) if r else None
    if r is None or s is None or s.author_id != author_id:
        raise NotFound("reading not found")
    if r.ai or r.assignment_id is None:
        raise BadRequest("this was an AI reader, not a person")
    if (s := lock_sub(db, s.id)) is None:
        raise NotFound("reading not found")
    a = db.execute(select(CRAssignment).where(CRAssignment.id == r.assignment_id).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    if a is None or a.status == "reported":
        raise NotFound("reading not found")
    return r, s, a


def mark_helpful(db: Session, reading_id: str, author_id: str, helpful: bool, note: str = "") -> dict[str, Any]:
    """Tell the reader it helped. A public thank-you names the reader, so it happens only when the reader said yes to
    that; otherwise they hear, without a name either way, that their reading helped."""
    from agora.modules.moderation import api as mod

    _, s, a = _reading(db, reading_id, author_id)
    if a.helpful is not None:
        raise Conflict("already marked")
    note = note.strip()
    if note and not mod.check_text(note)[0]:
        raise BadRequest("the note was not accepted by the content filter")
    a.helpful = helpful
    # Neither side knows the other yet, so neither may learn from their own block: a reader who blocks a suspect still gets
    # the nameless thanks (a missing one would name the author).
    if helpful and a.reader_id and mod.may_deliver(db, a.reader_id, author_id):
        if a.thanks_ok:
            a.assist_id = _assist(db, author_id, a.reader_id, note if len(note) >= 40 else f"{note} {THANKS}".strip(), s.id)
        if a.assist_id is None:
            notify(db, a.reader_id, "coldread.helpful", "Your cold read helped an author", "Thank you for reading.", {})
    db.flush()
    return {"helpful": helpful, "assist_created": a.assist_id is not None}


def _assist(db: Session, giver: str, receiver: str, text: str, sub_id: str) -> str | None:
    try:
        from agora.modules.assists import api as assists_api

        with db.begin_nested():
            return assists_api.give(db, giver, receiver, text, "other", sub_id)["id"]
    except HTTPException:  # assists switched off, thanked recently, daily limit: the anonymous thank-you goes instead
        return None


def report_reading(db: Session, reading_id: str, author_id: str, reason: str, details: str) -> dict[str, Any]:
    """The author reports a reading: moderators get its text and who wrote it, it disappears from the author's page,
    earns the reader nothing, and the pair never meets again."""
    r, s, a = _reading(db, reading_id, author_id)
    words = "\n".join(f"{k}: {v}" for k, v in r.understood.items())
    file_report(db, author_id, f"coldread:reading:{r.id}", reason, f"Reported by the author. {details[:400]}\n{words[:1500]}", a.reader_id)
    a.status, a.avoid = "reported", True
    s.comparison = s.comparison_by = None  # it may repeat the reading's words
    db.flush()
    return {"reported": True}


def close(db: Session, sub_id: str, user_id: str) -> dict[str, Any]:
    """Ask no more readers. Whoever is reading right now may still answer."""
    if (s := lock_sub(db, own_sub(db, sub_id, user_id).id)) is None:
        raise NotFound("submission not found")
    shut(db, s)
    db.expire_all()
    return author_view(db, sub_id, user_id)


def delete_submission(db: Session, sub_id: str, user_id: str) -> None:
    _purge(db, own_sub(db, sub_id, user_id))


def _purge(db: Session, s: CRSubmission) -> None:
    """The text and the readings go. A reader keeps the credit for reading, and "never again" keeps holding.
    Locked first: an answer or an AI reading being written now is either in and deleted here, or finds no submission."""
    if (s := lock_sub(db, s.id)) is None:  # type: ignore[assignment]
        return
    db.execute(delete(CRReading).where(CRReading.submission_id == s.id))
    db.execute(delete(CRAssignment).where(CRAssignment.submission_id == s.id, CRAssignment.status != "answered", CRAssignment.avoid.is_(False),
                                          CRAssignment.opened_at.is_(None)))
    db.execute(update(CRAssignment).where(CRAssignment.submission_id == s.id, CRAssignment.status == "opened").values(status="expired"))
    db.delete(s)
    db.flush()


# ------------------------------------------------------------------ upkeep
def maintenance(db: Session, now: datetime | None = None, batch: int = 500) -> dict[str, int]:
    """Hourly job: expire what ran out, stop asking for old submissions, invite replacement readers."""
    from agora.jobs import each_item

    now = now or utcnow()
    late_invite, late_answer = now - timedelta(days=INVITE_TTL_DAYS), now - timedelta(minutes=ANSWER_DEADLINE_MINUTES)
    late = (((CRAssignment.status.in_(WAITING)) & (CRAssignment.created_at < late_invite))
            | ((CRAssignment.status == "opened") & (CRAssignment.opened_at < late_answer)))
    done = {"expired": 0, "closed": 0, "invited": 0}
    ids = list(db.scalars(select(CRAssignment.submission_id).where(late).distinct().limit(batch)))
    ids += db.scalars(select(CRSubmission.id).where(CRSubmission.status == "open").order_by(CRSubmission.created_at).limit(batch))
    for sid in dict.fromkeys(ids):  # one submission, one transaction: the same lock order as everyone else
        with each_item(db, "cold read readers"):
            sub = lock_sub(db, sid)
            done["expired"] += db.execute(update(CRAssignment).where(CRAssignment.submission_id == sid, late).values(status="expired")
                                          .execution_options(synchronize_session="fetch")).rowcount
            if sub is None or sub.status != "open":
                continue
            if aware(sub.created_at) < now - timedelta(days=OPEN_DAYS):
                shut(db, sub)
                done["closed"] += 1
            else:
                done["invited"] += match_readers(db, sid)
    return done


def outcomes(db: Session, days: int = 30) -> dict[str, int]:
    """Does the feature work? Counts only: never an id or a word."""
    since = utcnow() - timedelta(days=days)

    def n(model: Any, *where: Any) -> int:
        return db.scalar(select(func.count()).select_from(model).where(model.created_at >= since, *where)) or 0

    return {"days": days, "volunteers": db.scalar(select(func.count()).select_from(CRVolunteer).where(CRVolunteer.active.is_(True))) or 0,
            "submitted": n(CRSubmission), "got_a_reading": db.scalar(select(func.count(func.distinct(CRReading.submission_id))).where(
                CRReading.created_at >= since, CRReading.ai.is_(False))) or 0,
            "invited": n(CRAssignment, CRAssignment.status != "withheld"), "read": n(CRAssignment, CRAssignment.status == "answered"),
            "declined": n(CRAssignment, CRAssignment.status == "declined"), "helpful": n(CRAssignment, CRAssignment.helpful.is_(True)),
            "kept_apart": n(CRAssignment, CRAssignment.avoid.is_(True)), "ai_readings": n(CRReading, CRReading.ai.is_(True))}


# ------------------------------------------------------------------ data rights
def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    subs = list(db.scalars(select(CRSubmission.id).where(CRSubmission.author_id == user_id)))
    reads = db.execute(select(CRAssignment, CRReading.understood).outerjoin(CRReading, CRReading.assignment_id == CRAssignment.id)
                       .where(CRAssignment.reader_id == user_id, CRAssignment.status != "withheld")).all()
    return {"volunteer": bool(db.scalar(select(CRVolunteer.active).where(CRVolunteer.user_id == user_id))),
            "submissions": [author_view(db, sid, user_id) for sid in subs],
            "reads": [{"assignment_id": a.id, "status": a.status, "opened_at": aware(a.opened_at).isoformat() if a.opened_at else None,
                       "my_answers": words, "thanks_ok": a.thanks_ok} for a, words in reads]}


def delete_user_data(db: Session, user_id: str) -> int:
    n = 0
    for s in list(db.scalars(select(CRSubmission).where(CRSubmission.author_id == user_id))):
        _purge(db, s)
        n += 1
    db.execute(update(CRAssignment).where(CRAssignment.author_id == user_id).values(author_id=None))
    for a in list(db.scalars(select(CRAssignment).where(CRAssignment.reader_id == user_id))):
        a.reader_id, a.thanks_ok = None, False  # the author keeps the reading, without any link to the person
        if a.status in (*WAITING, "opened"):
            a.status = "expired"
        n += 1
    n += db.execute(delete(CRVolunteer).where(CRVolunteer.user_id == user_id)).rowcount
    db.flush()
    return n
