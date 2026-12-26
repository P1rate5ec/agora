"""Shared pieces: who may do what, row locks, the history and the notifications."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.auth import Principal
from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.groups import is_member, member_ids, membership
from agora.core.models import GroupMember, User
from agora.core.notify import notify
from agora.modules.moderation import api as moderation

from .models import Engagement, HistoryEntry, Lab, LabStaff, TrainingJob

STAFF_ROLE = "ftlab_staff"
ACTIVE = ("scoped", "agreed", "training", "trained", "accepted")  # these fill a place in the lab
OPEN = ("requested", *ACTIVE)
ENDED = ("declined", "cancelled", "failed")
LOCATIONS = ("group_workspace", "agora_managed")


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def staff_row(db: Session, lab_id: str, user_id: str) -> LabStaff | None:
    return db.scalars(select(LabStaff).where(LabStaff.lab_id == lab_id, LabStaff.user_id == user_id)).first()


def is_staff(db: Session, p: Principal, lab_id: str) -> bool:
    """Lab staff need the platform role (or admin) AND a staff row of this lab."""
    if p.is_agent or (STAFF_ROLE not in p.roles and not p.is_admin):
        return False
    return staff_row(db, lab_id, p.user_id) is not None


def places_taken(db: Session, lab_id: str, besides: str = "") -> int:
    return db.execute(select(func.count()).select_from(Engagement).where(
        Engagement.lab_id == lab_id, Engagement.status.in_(ACTIVE), Engagement.id != besides)).scalar_one()


def places_free(db: Session, lab: Lab) -> int:
    return max(0, lab.capacity - places_taken(db, lab.id))


def is_group_admin(db: Session, group_id: str, user_id: str) -> bool:
    m = membership(db, group_id, user_id)
    return m is not None and m.role == "admin"


def get_engagement(db: Session, p: Principal, eid: str) -> Engagement:
    e = db.get(Engagement, eid)
    if e is None or not (is_member(db, e.group_id, p.user_id) or is_staff(db, p, e.lab_id)):
        raise NotFound("engagement not found")
    return e


def lock(db: Session, e: Engagement) -> Engagement:
    """Fresh row under a lock, so two people cannot move the same engagement at once."""
    db.flush()
    q = select(Engagement).where(Engagement.id == e.id).execution_options(populate_existing=True)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()
    return db.scalars(q).one()


def require_staff(db: Session, p: Principal, e: Engagement) -> None:
    if not is_staff(db, p, e.lab_id):
        raise Forbidden("Only this lab's team can do this.")


def require_open(e: Engagement) -> None:
    if e.status not in OPEN:
        raise Conflict("This engagement is finished, so it can no longer be changed.")


def jobs_of(db: Session, e: Engagement) -> list[TrainingJob]:
    return list(db.scalars(select(TrainingJob).where(TrainingJob.engagement_id == e.id)
                           .order_by(TrainingJob.created_at, TrainingJob.id)))


def sync_status(db: Session, e: Engagement) -> None:
    """Between "agreed" and "trained" the status follows the training runs made for the agreed starting model."""
    if e.status not in ("agreed", "training", "trained"):
        return
    states = {j.status for j in jobs_of(db, e) if j.spec.get("base_model") == e.base_model}
    e.status = "training" if states & {"queued", "running"} else "trained" if "succeeded" in states else "agreed"


# ---- optional neighbours -----------------------------------------------------------------------------------------
def running(module: str) -> bool:
    """Whether another feature is switched on. The labs work without House Exam, payments or ownership records."""
    try:
        return bool(release.is_running(module))
    except KeyError:
        return False


# ---- the plan ----------------------------------------------------------------------------------------------------
def terms(e: Engagement) -> dict:
    return {"version": e.terms_version, "base_model": e.base_model, "training_location": e.training_location,
            "plan_note": e.plan_note, "plan_spec": e.plan_spec, "milestones": e.milestones,
            "acceptance": {"mode": e.acceptance_mode, "exam_id": e.acceptance_exam_id,
                           "exam_version": e.acceptance_exam_version, "threshold": e.acceptance_threshold},
            "price_minor": e.price_minor, "currency": e.currency}


def terms_sha256(e: Engagement) -> str:
    """Fingerprint of the whole plan: agreeing names it, so nobody agrees to a plan they did not see."""
    return hashlib.sha256(json.dumps({"engagement_id": e.id, **terms(e)}, sort_keys=True).encode()).hexdigest()


# ---- history and notifications -----------------------------------------------------------------------------------
def record(db: Session, e: Engagement, kind: str, actor_id: str | None = None, note: str = "") -> None:
    db.add(HistoryEntry(engagement_id=e.id, kind=kind, actor_id=actor_id, note=note[:2000]))
    db.flush()


def _tell(db: Session, e: Engagement, user_ids: set[str], step: str, title: str, body: str, skip: str | None) -> None:
    for uid in sorted(user_ids - {skip or ""}):
        notify(db, uid, f"ftlabs.{step}", title, body, {"engagement_id": e.id, "link": f"/fine-tuning-labs/{e.id}"})


def group_admins(db: Session, group_id: str) -> set[str]:
    return set(db.scalars(select(GroupMember.user_id).join(User, User.id == GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.left_at.is_(None), GroupMember.role == "admin",
        User.is_agent.is_(False))))


def tell_group(db: Session, e: Engagement, step: str, title: str, body: str = "", skip: str | None = None) -> None:
    """The group's admins (they decide) and the person who asked, while still a member."""
    asked = {e.requested_by} & set(member_ids(db, e.group_id, humans_only=True))
    _tell(db, e, group_admins(db, e.group_id) | asked, step, title, body, skip)


def lab_team(db: Session, lab_id: str) -> set[str]:
    """The lab's experts, else whoever opened the lab."""
    team = set(db.scalars(select(LabStaff.user_id).where(LabStaff.lab_id == lab_id)))
    lab = None if team else db.get(Lab, lab_id)
    return team or ({lab.created_by} if lab and lab.created_by != "deleted" else set())


def tell_staff(db: Session, e: Engagement, step: str, title: str, body: str = "", skip: str | None = None) -> None:
    """The experts working on it, else the lab's whole team, else whoever opened the lab."""
    team = lab_team(db, e.lab_id)
    to = (set(e.staff_ids or []) & team) or team
    if skip:  # nobody hears from a person they blocked, or who blocked them
        to = to - moderation.blocked_ids(db, skip)
    _tell(db, e, to, step, title, body, skip)
