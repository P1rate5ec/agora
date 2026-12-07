"""Group interviews: a private interview channel between a group's members and a newcomer, then an admin decision."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.ids import new_id, utcnow
from agora.core.models import User
from agora.core.notify import notify

from .models import FitRating, Interview
from .service import _add_participants, _blocked, _jitsi_url, _name, rating_delay


def start_group_interview(db: Session, group_id: str, newcomer_id: str, admin_id: str) -> Interview:
    groups.require_group_admin(db, group_id, admin_id)
    if db.get(User, newcomer_id) is None:
        raise NotFound("user not found")
    if groups.is_member(db, group_id, newcomer_id):
        raise Conflict("already a member")
    members = groups.member_ids(db, group_id, humans_only=True)
    if any(_blocked(db, m, newcomer_id) for m in members):
        raise Forbidden("cannot interview this user")
    real = groups.get_group(db, group_id)
    ig = groups.create_group(db, f"Interview: {_name(db, newcomer_id)} / {real.name}"[:200], admin_id,
                             [*members, newcomer_id], kind="interview", meta={"for_group": group_id})
    iv_id = new_id()
    jitsi = _jitsi_url(iv_id)
    groups.post_to_group(db, ig.id, f"Welcome. This is a private interview channel.\nVideo call (Jitsi): {jitsi}", topic="interview")
    iv = Interview(id=iv_id, kind="group", group_id=group_id, interview_group_id=ig.id, newcomer_id=newcomer_id, jitsi_url=jitsi,
                   conversation_id=ig.zulip_channel_id, participant_ids=list(dict.fromkeys([*members, newcomer_id])),
                   rate_due_at=utcnow() + rating_delay())
    db.add(iv)
    _add_participants(db, iv)
    db.flush()
    for uid in iv.participant_ids:
        notify(db, uid, "group_interview", "Group interview opened", "A private interview channel is ready.", {"interview_id": iv.id})
    return iv


def decide_group_interview(db: Session, interview_id: str, admin_id: str, admit: bool) -> Interview:
    iv = db.get(Interview, interview_id)
    if iv is None or iv.kind != "group" or not iv.group_id:
        raise NotFound("interview not found")
    groups.require_group_admin(db, iv.group_id, admin_id)
    if iv.decision:
        raise Conflict("already decided")
    iv.decision = "admitted" if admit else "declined"
    iv.status = "closed"
    if admit and iv.newcomer_id:
        groups.add_member(db, iv.group_id, iv.newcomer_id)
    if iv.newcomer_id:
        notify(db, iv.newcomer_id, "group_interview_decision",
               "You were admitted" if admit else "Interview result",
               "Welcome to the group." if admit else "The group has decided not to admit you at this time.",
               {"group_id": iv.group_id})
    return iv


def group_ratings_summary(db: Session, interview_id: str, admin_id: str) -> dict:
    """For group admins deciding: counts only, never who said what."""
    iv = db.get(Interview, interview_id)
    if iv is None or iv.kind != "group" or not iv.group_id:
        raise NotFound("interview not found")
    groups.require_group_admin(db, iv.group_id, admin_id)
    rows = db.execute(select(FitRating.good_fit).where(FitRating.interview_id == iv.id)).scalars().all()
    return {"yes": sum(1 for r in rows if r), "no": sum(1 for r in rows if not r)}
