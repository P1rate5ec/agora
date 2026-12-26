"""Finding readers: who may be asked to read, and who is asked. Never anyone who knows the author."""
from __future__ import annotations

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from agora.core.models import GroupMember, User
from agora.core.notify import notify

from .models import CRAssignment, CRSubmission, CRVolunteer

MAX_OPEN_INVITES = 3
SPARE_OPENS = 2  # an abstract is seen by at most this many people more than the readings it asked for
ACTIVE = ("invited", "withheld", "opened", "answered")
WAITING = ("invited", "withheld")  # for the author


def one_at_a_time(db: Session, what: str) -> None:
    """Serialize "count, then act" until commit (Postgres; SQLite serializes writers by itself)."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"coldread.{what}"})


def lock_sub(db: Session, submission_id: str) -> CRSubmission | None:
    """The submission as it is now, locked until commit; None when it was deleted. Every path that changes a
    submission or its assignments takes this lock first, so none overwrites or outlives another, and none can
    deadlock with another by locking an assignment first."""
    db.flush()
    return db.execute(select(CRSubmission).where(CRSubmission.id == submission_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def shut(db: Session, sub: CRSubmission) -> None:
    """Ask no more readers: invitations nobody opened end too. Whoever is reading right now may still answer."""
    sub.status = "closed"
    db.flush()
    db.execute(update(CRAssignment).where(CRAssignment.submission_id == sub.id, CRAssignment.status.in_(WAITING))
               .values(status="expired").execution_options(synchronize_session="fetch"))


def max_opens(sub: CRSubmission) -> int:
    return sub.readers_wanted + SPARE_OPENS


def opened_count(db: Session, sub_id: str) -> int:
    """How many people have seen the abstract, whether or not they answered."""
    return db.scalar(select(func.count()).select_from(CRAssignment).where(
        CRAssignment.submission_id == sub_id, CRAssignment.opened_at.is_not(None))) or 0


def _group_peers(db: Session, uid: str) -> set[str]:
    mine = select(GroupMember.group_id).where(GroupMember.user_id == uid, GroupMember.left_at.is_(None))
    return set(db.scalars(select(GroupMember.user_id).where(GroupMember.group_id.in_(mine), GroupMember.left_at.is_(None))))


def fields_of(db: Session, uid: str) -> set[str]:
    from agora.modules.matching import api as matching
    return {f.lower() for f in matching.fields_of(db, uid)}


def _coauthors(db: Session, author: str, author_keys: set[str], reader: str) -> bool:
    """Do they share a paper? Claimed (unverified) co-authorship counts too: it errs on the side of a stranger."""
    from agora.modules.integrations import api as integ
    return bool(author_keys & integ.own_author_keys(db, reader)
                or integ.coauthor_keys(db, reader) & integ.own_author_keys(db, author))


def match_readers(db: Session, submission_id: str) -> int:
    """Invite volunteers until the submission has the readers it asked for. Safe to call again at any time."""
    from agora.modules.integrations import api as integ
    from agora.modules.moderation import api as mod
    from agora.modules.requests import api as requests

    # Locked: the hourly job, a declined invitation and the author's own request never invite for one place twice.
    sub = lock_sub(db, submission_id)
    if sub is None or sub.status != "open" or not mod.is_reachable(db, sub.author_id):
        return 0
    rows = db.execute(select(CRAssignment.reader_id, CRAssignment.status).where(CRAssignment.submission_id == sub.id)).all()
    need = sub.readers_wanted - sum(1 for _, st in rows if st in ACTIVE)
    seen = opened_count(db, sub.id)
    if need > 0 and seen >= max_opens(sub):  # readers who left without answering saw it too: no more strangers
        shut(db, sub)
        return 0
    need = min(need, max_opens(sub) - seen - sum(1 for _, st in rows if st in WAITING))
    if need <= 0:
        return 0
    one_at_a_time(db, "match")  # MAX_OPEN_INVITES counts a reader's invitations over all submissions
    author = sub.author_id
    excluded = {author} | {r for r, _ in rows if r} | _group_peers(db, author) | set(requests.connections_of(db, author))
    excluded |= {r for r in db.scalars(select(CRAssignment.reader_id).where(CRAssignment.author_id == author, CRAssignment.avoid.is_(True))) if r}
    busy = dict(db.execute(select(CRAssignment.reader_id, func.count()).where(
        CRAssignment.status.in_(("invited", "opened"))).group_by(CRAssignment.reader_id)).all())
    met = set(db.scalars(select(CRAssignment.reader_id).where(CRAssignment.author_id == author)))
    last = dict(db.execute(select(CRAssignment.reader_id, func.max(CRAssignment.created_at)).group_by(CRAssignment.reader_id)).all())
    pool = [u for u in db.scalars(select(CRVolunteer.user_id).join(User, User.id == CRVolunteer.user_id).where(
        CRVolunteer.active.is_(True), User.status == "active", User.is_agent.is_(False)))
        if u not in excluded and busy.get(u, 0) < MAX_OPEN_INVITES]
    # Fresh eyes first, then the least busy, then whoever was asked longest ago.
    pool.sort(key=lambda u: (u in met, busy.get(u, 0), last[u].timestamp() if u in last else 0.0, u))
    author_fields = fields_of(db, author) if sub.target == "outside_field" else set()
    author_coauthors = integ.coauthor_keys(db, author)
    n = 0
    for uid in pool:
        if n >= need:
            break
        if sub.target != "anyone":
            theirs = fields_of(db, uid)
            if not theirs or (sub.target == "outside_field" and theirs & author_fields) or (
                    sub.target == "field" and sub.target_field.lower() not in theirs):
                continue
        # The author sees how many were invited, never who: a volunteer they blocked must not change that number.
        if not mod.may_deliver(db, author, uid) or _coauthors(db, author, author_coauthors, uid):
            continue
        withheld = author in mod.blocked_by(db, uid)
        a = CRAssignment(submission_id=sub.id, author_id=author, reader_id=uid, status="withheld" if withheld else "invited")
        db.add(a)
        db.flush()
        if not withheld:
            notify(db, uid, "coldread.invited", "A stranger would like a 60-second cold read",
                   "You will see an unpublished abstract once, for 60 seconds, in confidence.", {"assignment_id": a.id})
        n += 1
    return n
