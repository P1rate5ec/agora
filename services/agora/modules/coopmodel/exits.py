"""Leaving, and everything that must follow when people or groups change (`settle`).

`settle` brings a co-op in line with the groups as they are now. Every change and the co-op's own page run it under
the lock, the event handlers and an hourly job run it too, so nothing depends on one event having been heard (events
do not reach a module that is switched off)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import GroupMember

from . import access, calc, rounds, votes
from .models import CMContribution, CMCoop, CMDecision, CMInvite, CMMember, CMModelVersion, CMPurge, CMRound


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def member_of(db: Session, coop_id: str, group_id: str, status: str = "active") -> CMMember:
    m = db.execute(select(CMMember).where(CMMember.coop_id == coop_id, CMMember.group_id == group_id,
                                          CMMember.status == status)).scalar_one_or_none()
    if m is None:
        raise NotFound("not an active member")
    return m


def _take_out_data(db: Session, coop: CMCoop, group_id: str, *, left: bool) -> list[CMContribution]:
    rows = list(db.execute(select(CMContribution).where(
        CMContribution.coop_id == coop.id, CMContribution.group_id == group_id)).scalars())
    for c in rows:
        if c.status in ("active", "pending"):
            c.status = "withdrawn"
    db.flush()
    rounds.drop_data(db, coop, rows, left=left)
    return rows


def leave(db: Session, user_id: str, coop_id: str, group_id: str) -> dict[str, Any]:
    """Give notice. The group's data is out of future rounds at once; its seat and vote end when the notice does."""
    access.require_view(db, access.get_coop(db, coop_id), user_id)
    coop = access.lock_coop(db, coop_id)
    seat = access.require_seat(db, coop, user_id, group_id)
    groups.require_group_admin(db, group_id, user_id)
    access.require_open(coop)
    m = seat.member
    if m.leaving_at is not None:
        raise Conflict("your group already gave notice")
    ex = coop.rulebook["exit"]
    days = int(ex.get("notice_days") or 0)
    if len(access.members(db, coop.id)) == 1:
        days = 0  # nobody to give notice to: leaving closes the co-op
    m.leaving_at = utcnow() + timedelta(days=days)
    _take_out_data(db, coop, group_id, left=False)
    out = {"left": group_id if days == 0 else None, "leaving_at": m.leaving_at.isoformat(), "notice_days": days,
           "data_policy": ex["data_policy"], "future_versions_exclude_their_data": True,
           "purge_requested": ex["data_policy"] == "purge_request", "reregistered_versions": []}
    if days == 0:
        out["reregistered_versions"] = finish_exit(db, coop, m)
    else:
        access.tell_reps(db, coop, "notice_given", "A member group gave notice to leave", {}, {group_id})
    out["coop_status"] = coop.status
    return out


def stay(db: Session, user_id: str, coop_id: str, group_id: str) -> None:
    """Take the notice back. Withdrawn data stays withdrawn; the group can list it again."""
    access.require_view(db, access.get_coop(db, coop_id), user_id)
    coop = access.lock_coop(db, coop_id)
    seat = access.require_seat(db, coop, user_id, group_id)
    if not seat.is_admin:
        raise Forbidden("group admins only")
    if seat.member.leaving_at is None:
        raise Conflict("your group has not given notice")
    seat.member.leaving_at = None
    access.tell_reps(db, coop, "notice_taken_back", "A member group is staying after all", {}, {group_id})
    db.flush()


def finish_exit(db: Session, coop: CMCoop, m: CMMember) -> list[str]:
    """The group is out. Returns the versions whose shares changed. Shares always still add up to 100 %."""
    gid, ex = m.group_id, coop.rulebook.get("exit") or {}
    rep = m.rep_user_id
    m.status, m.left_at, m.leaving_at, m.rep_user_id = "left", utcnow(), None, ""
    db.flush()
    if rep:
        groups.remove_member(db, coop.council_group_id, rep)
    data = _take_out_data(db, coop, gid, left=True)
    touched = _reassign(db, coop, gid, bool(ex.get("retain_released_shares", True)))
    remaining = access.members(db, coop.id)
    for old in db.execute(select(CMPurge).where(CMPurge.coop_id == coop.id)).scalars():
        if gid in old.waiting:  # it can no longer answer here; say so instead of waiting for ever
            old.waiting, old.confirmed = [g for g in old.waiting if g != gid], {**old.confirmed, gid: "left"}
    listed = [c for c in data if c.status == "withdrawn"]
    if ex.get("data_policy") == "purge_request" and remaining and listed:
        db.add(CMPurge(coop_id=coop.id, group_id=gid, items=[{"name": c.name, "sha256": c.sha256} for c in listed],
                       waiting=[x.group_id for x in remaining], confirmed={}))
        access.tell_reps(db, coop, "delete_copies", "A group left: delete your copies of its data")
    if not remaining:
        close_coop(db, coop)
    else:
        access.tell_reps(db, coop, "member_left", "A member group left")
    events.publish(db, "coopmodel.member_left", {"coop_id": coop.id, "group_id": gid})
    db.flush()
    return touched


def _reassign(db: Session, coop: CMCoop, gid: str, retain_released: bool) -> list[str]:
    touched = []
    for v in db.execute(select(CMModelVersion).where(CMModelVersion.coop_id == coop.id)).scalars():
        if gid not in v.shares or (v.status == "released" and retain_released) or v.status == "withdrawn":
            continue
        if len(v.shares) < 2:  # made from this group's data alone: nobody else may hold or release it
            if v.status == "trained":
                v.status = "withdrawn"
                v.register_history = [*v.register_history, {"event": "withdrawn", "group_id": gid, "shares": v.shares}]
            continue
        v.shares = _without(db, v, gid)
        v.register_history = [*v.register_history, {"event": "member_exit", "group_id": gid, "shares": v.shares}]
        touched.append(v.id)
    db.flush()
    return touched


def _without(db: Session, v: CMModelVersion, gid: str) -> dict[str, int]:
    """Shares of the holders that stay, worked out again from the round's own units, so that rounding never builds up
    over several exits. Older versions without that record: the leaver's share pro rata."""
    r = db.get(CMRound, v.round_id)
    units = {g: r.weights[g] for g in v.shares if g != gid and g in r.weights} if r else {}
    basis = (v.terms or {}).get("ownership_basis")
    if basis and len(units) == len(v.shares) - 1:
        return calc.ownership_shares(basis, units)
    return calc.redistribute(v.shares, gid)


def close_coop(db: Session, coop: CMCoop) -> None:
    if coop.status == "closed":
        return
    coop.status, coop.closed_at = "closed", utcnow()
    for r in db.execute(select(CMRound).where(CMRound.coop_id == coop.id, CMRound.status.in_(rounds.OPEN))).scalars():
        rounds.close(db, coop, r, "The co-op closed.")
    for d in votes.open_decisions(db, coop.id):
        d.status, d.outcome = "withdrawn", "The co-op closed."
    for m in access.members(db, coop.id, "pending"):
        m.status = "declined"
        access.notify(db, m.rep_user_id, "coopmodel.application_declined", "The co-op you applied to has closed", coop.name,
                      {"coop_id": coop.id})
    for i in db.execute(select(CMInvite).where(CMInvite.coop_id == coop.id, CMInvite.status == "pending")).scalars():
        i.status = "withdrawn"
    for m in access.members(db, coop.id):
        m.leaving_at = None
    access.tell_reps(db, coop, "closed", "Your co-op is closed")
    db.flush()


def h_dissolve(db: Session, p: dict[str, Any]) -> dict[str, Any]:
    coop = access.get_coop(db, str(p["payload"].get("coop_id")))
    close_coop(db, coop)  # ends every open vote, this one too; votes.counted then records it as applied
    return {"closed": coop.id}


# ---- the representative
def set_representative(db: Session, user_id: str, coop_id: str, group_id: str, new_user_id: str) -> CMMember:
    access.require_view(db, access.get_coop(db, coop_id), user_id)
    coop = access.lock_coop(db, coop_id)
    seat = access.require_seat(db, coop, user_id, group_id)
    if not seat.is_admin:
        raise Forbidden("only an admin of your group can choose its representative")
    access.require_open(coop)
    m = seat.member
    from agora.core.models import User

    u = db.get(User, new_user_id)
    if u is None or u.is_agent or not groups.is_member(db, group_id, new_user_id):
        raise NotFound("choose a person from your own group")
    if not u.adult_confirmed:
        raise Forbidden("a representative must be 18 or older")
    if any(x.rep_user_id == new_user_id for x in access.members(db, coop.id) if x.id != m.id):
        raise Conflict("this person already represents another group here")
    from agora.modules.groups import api as gapi

    old, m.rep_user_id = m.rep_user_id, new_user_id
    db.flush()
    gapi.admit(db, coop.council_group_id, new_user_id, via="added", by_user_id=user_id, chosen=new_user_id == user_id)
    if old and old != new_user_id:
        groups.remove_member(db, coop.council_group_id, old)
    if new_user_id != user_id:
        access.notify(db, new_user_id, "coopmodel.representative", "You now represent your group in a co-op", coop.name,
                      {"coop_id": coop.id})
    db.flush()
    return m


def vacate(db: Session, coop: CMCoop, user_id: str) -> None:
    """This representative no longer acts for their group: empty the seat and ask its admins for another person."""
    for m in access.members(db, coop.id):
        if m.rep_user_id == user_id:
            m.rep_user_id = ""
            db.flush()
            groups.remove_member(db, coop.council_group_id, user_id)
            access.tell_admins(db, m.group_id, coop, "seat_empty", "Your group needs a new representative in a co-op")


def settle(db: Session, coop: CMCoop) -> CMCoop:
    """Call with the co-op locked."""
    if coop.status != "active":
        return coop
    # A council has no admins: nobody may alone remove a representative, change the voting rules or close it.
    for gm in db.execute(select(GroupMember).where(GroupMember.group_id == coop.council_group_id, GroupMember.role == "admin",
                                                   GroupMember.left_at.is_(None))).scalars():
        gm.role = "member"
    votes.sync(db, coop)
    now = utcnow()
    for m in access.members(db, coop.id):
        if m.status != "active":  # a nested settle (removing a representative raises an event) was faster
            continue
        if access.is_archived(db, m.group_id) or (m.leaving_at is not None and aware(m.leaving_at) <= now):
            finish_exit(db, coop, m)
        elif m.rep_user_id and not (groups.is_member(db, m.group_id, m.rep_user_id)
                                    and groups.is_member(db, coop.council_group_id, m.rep_user_id)):
            vacate(db, coop, m.rep_user_id)
    for m in access.members(db, coop.id, "pending"):
        if access.is_archived(db, m.group_id):
            m.status = "withdrawn"
    if access.is_archived(db, coop.council_group_id):
        close_coop(db, coop)
    db.flush()
    return coop


def confirm_purge(db: Session, user_id: str, purge_id: str) -> CMPurge:
    p = db.get(CMPurge, purge_id)
    coop = db.get(CMCoop, p.coop_id) if p else None
    if p is None or coop is None or not access.seats(db, coop, user_id):
        raise NotFound("request not found")
    coop = access.lock_coop(db, p.coop_id)
    rep = access.require_rep(db, coop, user_id)
    p = db.get(CMPurge, purge_id)
    if p is None or rep.group_id not in p.waiting:
        raise Conflict("your group has nothing to confirm here")
    p.waiting = [g for g in p.waiting if g != rep.group_id]
    p.confirmed = {**p.confirmed, rep.group_id: utcnow().isoformat()}
    if not p.waiting:
        access.tell_admins(db, p.group_id, coop, "copies_deleted", "Every group says it deleted your data")
    db.flush()
    return p


def coops_of_group(db: Session, group_id: str) -> list[str]:
    a = select(CMMember.coop_id).where(CMMember.group_id == group_id, CMMember.status.in_(("active", "pending")))
    return sorted(set(db.execute(select(CMCoop.id).where(CMCoop.status == "active", or_(
        CMCoop.council_group_id == group_id, CMCoop.id.in_(a)))).scalars()))


def settle_group(db: Session, group_id: str) -> None:
    for cid in coops_of_group(db, group_id):
        settle(db, access.lock_coop(db, cid))


def finish_due(db: Session, now: datetime | None = None) -> int:
    """Job: end memberships whose notice is over, close what must close. Returns how many co-ops were looked at."""
    due = db.execute(select(CMMember.coop_id).where(CMMember.status == "active", CMMember.leaving_at.is_not(None),
                                                    CMMember.leaving_at <= (now or utcnow()))).scalars()
    # Also co-ops with an open vote: one that ended while the module was off has to be answered.
    open_votes = db.execute(select(CMDecision.coop_id).where(CMDecision.status == "open")).scalars()
    ids = sorted({*due, *open_votes})
    for cid in ids:
        settle(db, access.lock_coop(db, cid))
    return len(ids)
