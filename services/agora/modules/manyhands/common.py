"""Small helpers shared by the Many Hands services: locking, roles, text checks."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from .models import MHInvite, MHLab, MHStudy, MHSubmission

OPEN = ("recruiting", "closed")  # frozen and not yet released or cancelled
GONE = "deleted"


def aware(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=UTC)


def to_utc(d: datetime | None) -> datetime | None:
    """A time without a zone is taken as UTC; any other zone is converted, not dropped."""
    return d if d is None else aware(d).astimezone(UTC)  # type: ignore[union-attr]


def past_deadline(s: MHStudy) -> bool:
    return s.deadline is not None and utcnow() > aware(s.deadline)  # type: ignore[operator]


def get_study(db: Session, study_id: str, lock: bool = False) -> MHStudy:
    q = select(MHStudy).where(MHStudy.id == study_id)
    if lock:  # one writer per study at a time (no-op on SQLite)
        q = q.with_for_update().execution_options(populate_existing=True)
    s = db.scalars(q).first()
    if s is None:
        raise NotFound("study not found")
    return s


def may_reach(db: Session, a: str, b: str) -> bool:
    from agora.modules.moderation import api as moderation

    return bool(moderation.may_reach(db, a, b))


def check_texts(*texts: str) -> None:
    from agora.modules.moderation import api as moderation

    for t in texts:
        if not t:
            continue
        ok, reasons = moderation.check_text(t)
        if not ok:
            raise BadRequest("this text cannot be posted: " + ", ".join(reasons))


def labs_of(db: Session, study_id: str) -> list[MHLab]:
    return list(db.scalars(select(MHLab).where(MHLab.study_id == study_id).order_by(MHLab.signed_at, MHLab.id)))


def active(labs: list[MHLab]) -> list[MHLab]:
    return [lab for lab in labs if lab.status != "dropped"]


def submissions(db: Session, study_id: str) -> list[MHSubmission]:
    return list(db.scalars(select(MHSubmission).where(MHSubmission.study_id == study_id)
                           .order_by(MHSubmission.submitted_at, MHSubmission.id)))


def submission_of(db: Session, lab_id: str) -> MHSubmission | None:
    return db.scalars(select(MHSubmission).where(MHSubmission.lab_id == lab_id)).first()


def my_group_ids(db: Session, user_id: str) -> set[str]:
    return {g.id for g in groups.groups_of(db, user_id)}


def lab_for(db: Session, s: MHStudy, user_id: str, labs: list[MHLab] | None = None) -> MHLab | None:
    """The lab this person takes part through: the one they sign for, else one of their groups. Never the proposer."""
    if user_id == s.proposer_id:
        return None
    labs = labs_of(db, s.id) if labs is None else labs
    mine = [lab for lab in labs if lab.rep_user_id == user_id]
    if not mine:
        ids = my_group_ids(db, user_id)
        mine = [lab for lab in labs if lab.group_id in ids]
    return next((lab for lab in mine if lab.status != "dropped"), mine[0] if mine else None)


def invite_of(db: Session, study_id: str, user_id: str) -> MHInvite | None:
    return db.scalars(select(MHInvite).where(MHInvite.study_id == study_id, MHInvite.user_id == user_id)).first()


def visible(db: Session, study_id: str, user_id: str, lock: bool = False) -> MHStudy:
    """Drafts: proposer only. Taking part: always. Anyone else: never across a block, and not once cancelled.
    Every refusal is the same 404."""
    s = get_study(db, study_id, lock)
    if s.proposer_id == user_id:
        return s
    if s.status != "draft" and lab_for(db, s, user_id) is not None:
        return s
    if s.status in ("draft", "cancelled") or s.proposer_id == GONE or not may_reach(db, s.proposer_id, user_id):
        raise NotFound("study not found")
    return s


def display_names(db: Session, ids: set[str]) -> dict[str, str]:
    rows = db.execute(select(User.id, User.display_name).where(User.id.in_(ids))) if ids else []
    return {uid: name or "A member" for uid, name in rows}


def tell(db: Session, user_id: str, kind: str, title: str, s: MHStudy) -> None:
    if user_id and user_id != GONE:
        notify(db, user_id, f"manyhands.{kind}", title, s.title[:200], {"study_id": s.id, "link": f"/many-hands/{s.id}"})
