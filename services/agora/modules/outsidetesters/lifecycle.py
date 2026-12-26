"""Time and deletion: reminders, overdue answers, expired sessions, public dates, and closed accounts."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from .common import admin_ids, aware, get_finding, get_programme, notify
from .findings import erase, public_at
from .models import Enrollment, Finding, Probe, Programme, RoomSession
from .service import lose_arbiter

REMIND_BEFORE = timedelta(days=3)
REQUEST_DAYS = 30


def advance_due(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job. Everything here only tells people or ends access: the dates themselves work without it."""
    from agora.jobs import each_item

    now = now or utcnow()
    done = {"sessions": 0, "requests": 0, "reminders": 0, "public": 0}
    r = db.execute(update(RoomSession).where(RoomSession.status == "open", RoomSession.expires_at <= now)
                   .values(status="expired", closed_at=now))
    done["sessions"] = int(getattr(r, "rowcount", 0) or 0)
    for eid in list(db.execute(select(Enrollment.id).where(Enrollment.status == "pending",
                                                           Enrollment.agreed_rules_at <= now - timedelta(days=REQUEST_DAYS))).scalars()):
        with each_item(db, "outside testers request"):
            _close_request(db, eid, now)
            done["requests"] += 1
    due = select(Finding.id).where(or_(
        (Finding.status == "submitted") & (Finding.triage_due_at <= now + REMIND_BEFORE),
        (Finding.status == "disputed") & (Finding.dispute_due_at <= now + REMIND_BEFORE),
        Finding.status.in_(("submitted", "accepted", "rejected", "disputed")) & (Finding.disclose_at <= now)
        & Finding.reminded.not_like("%public%")))
    for fid in list(db.execute(due).scalars()):
        with each_item(db, "outside testers finding"):
            _remind(db, fid, now, done)
    return done


def _close_request(db: Session, eid: str, now: datetime) -> None:
    row = db.get(Enrollment, eid)
    if row is None or db.get(Programme, row.programme_id) is None:
        return
    p = get_programme(db, row.programme_id, lock=True)  # the lock the owner's answer takes too
    e = db.get(Enrollment, eid, populate_existing=True)
    if e is None or e.status != "pending":  # answered or taken back since the job listed it
        return
    # "withdrawn": the owner did not decide, so the person may ask again
    e.status, e.decided_at, e.note = "withdrawn", now, "The owner did not answer in time."
    notify(db, e.tester_id, "Your request to test was not answered in time: you can ask again", p)


def _remind(db: Session, fid: str, now: datetime, done: dict[str, int]) -> None:
    f = db.get(Finding, fid)
    p = db.get(Programme, f.programme_id) if f else None
    if f is None or p is None:
        return
    f = get_finding(db, p, fid, lock=True)
    sent = set(filter(None, f.reminded.split(",")))
    triage_due, dispute_due = aware(f.triage_due_at), aware(f.dispute_due_at)
    owners = admin_ids(db, p.owner_group_id)

    def once(code: str, to: str | list[str], title: str) -> None:
        if code not in sent:
            sent.add(code)
            notify(db, to, title, p, f)
            done["reminders"] += 1

    if f.status == "submitted" and triage_due:
        if now >= triage_due:
            once("late", owners, "Your time to answer a finding is over: the tester can now go to the arbiter")
            once("ask", f.tester_id, "The owner did not answer your finding in time: you can ask the arbiter")
        else:
            once("soon", owners, "A finding needs your answer soon")
    if f.status == "disputed" and dispute_due:
        if now >= dispute_due:
            once("arb", owners, "The arbiter did not decide in time: you can name another one")
        elif p.arbiter_status == "accepted":
            once("arbsoon", p.arbiter_id, "Your decision as arbiter is due soon")
    if now >= public_at(p, f) and "public" not in sent and f.status in ("submitted", "accepted", "rejected", "disputed"):
        sent.add("public")
        if f.status != "rejected":
            notify(db, owners, "The public date of a finding has come: its title is now public", p, f)
        notify(db, f.tester_id, "The public date of your finding has come: you can publish the details", p, f)
        done["public"] += 1
    f.reminded = ",".join(sorted(sent))


# --- closed accounts ---------------------------------------------------------------------------------------
def delete_user_data(db: Session, user_id: str) -> None:
    """Accepted findings are the owner's record (text kept, tester anonymised, also when a dispute about their
    severity is open); every other finding is erased. An arbiter who leaves is replaced by the owner."""
    alias: dict[str, str] = {}

    def anon(pid: str) -> str:
        return alias.setdefault(pid, f"deleted:{len(alias)}:{pid[:12]}:{_nonce()}"[:64])

    for f in db.execute(select(Finding).where(Finding.tester_id == user_id)).scalars().all():
        if f.accepted_at is not None:
            f.status, f.dispute_statement = "accepted", ""
        elif f.status != "withdrawn":
            erase(f)
        f.tester_id = anon(f.programme_id)
    for e in db.execute(select(Enrollment).where(Enrollment.tester_id == user_id)).scalars().all():
        e.tester_id, e.evidence, e.note = anon(e.programme_id), [], ""
        e.status = "withdrawn"
    for m in (RoomSession, Probe):
        for pid in list(db.execute(select(m.programme_id).where(m.tester_id == user_id).distinct()).scalars()):
            values = {"tester_id": anon(pid), **({"status": "closed"} if m is RoomSession else {})}
            db.execute(update(m).where(m.tester_id == user_id, m.programme_id == pid).values(**values))
    for p in db.execute(select(Programme).where(or_(Programme.created_by == user_id, Programme.arbiter_id == user_id,
                                                    Programme.target_by == user_id))).scalars().all():
        if p.target_by == user_id:  # the seal module erased the sealed files with their owner's account
            p.target_seal_id = p.target_sha256 = p.target_by = None
            notify(db, [a for a in admin_ids(db, p.owner_group_id) if a != user_id],
                   "The system under test is no longer in the sealed room: add it again", p)
        if p.created_by == user_id:
            p.created_by = "deleted"
        if p.arbiter_id == user_id:
            p.arbiter_id = "deleted"
            if p.status != "closed":
                lose_arbiter(db, p, "gone")
            p.arbiter_status = "gone"
    db.flush()


def _nonce() -> str:
    from agora.core.ids import new_id

    return new_id()[-12:]
