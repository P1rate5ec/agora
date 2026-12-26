"""Group interviews: a private interview channel between a group's members and a newcomer, then an admin decision."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.ids import new_id, utcnow
from agora.core.models import User
from agora.core.notify import notify

from .models import FitRating, Interview, InterviewParticipant
from .service import _add_participants, _blocked, _jitsi_url, _name, rating_delay


def _groups_api():
    try:
        from agora.modules.groups import api
    except ImportError as exc:  # fail closed: without consent tracking nobody is put in a channel
        raise HTTPException(status_code=503, detail="groups are unavailable; try again later") from exc
    return api


def _may_reach(db: Session, a: str, b: str) -> bool:
    try:
        from agora.modules.moderation import api as mod
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="safety checks are unavailable; try again later") from exc
    return bool(mod.may_reach(db, a, b))


def _is_minor(db: Session, user_id: str) -> bool:
    from agora.modules.moderation import api as mod

    return bool(mod.is_minor(db, user_id))


def start_group_interview(db: Session, group_id: str, newcomer_id: str, admin_id: str) -> Interview:
    """Open a private interview channel. Nobody is put in it without consent (third-pass audit N2): a newcomer who
    asked to join (pending join request) is added; anyone else gets an invite they must accept. Younger members of
    the group are invited, never added. An unsolicited invite needs `may_reach` between the admin and the newcomer.
    With a younger newcomer, other members are only invited and only if they may reach the newcomer.
    An invited person becomes a participant when they accept (`on_room_joined`), never before.
    One open interview per newcomer and group: asking again returns the open one (never a second chat channel), or
    says it is already open when another admin started it and this one is not in it."""
    groups.require_group_admin(db, group_id, admin_id)
    if db.get(User, newcomer_id) is None:
        raise NotFound("user not found")
    gapi = _groups_api()
    gapi.lock_group(db, group_id)  # two clicks, or two admins, open one interview: the second sees the first
    if groups.is_member(db, group_id, newcomer_id):
        raise Conflict("already a member")
    members = groups.member_ids(db, group_id, humans_only=True)
    if any(_blocked(db, m, newcomer_id) for m in members):
        raise Forbidden("cannot interview this user")
    # someone who could not be admitted (archived group, ban, unreachable, no free seat) is not interviewed for it
    gapi.check_newcomer(db, group_id, newcomer_id, admin_id)
    running = open_interview(db, group_id, newcomer_id)
    if running is not None:
        if admin_id in (running.participant_ids or []):
            return running
        raise Conflict("an interview with this person is already open")
    asked = gapi.has_pending_join_request(db, group_id, newcomer_id)
    if not asked and not _may_reach(db, admin_id, newcomer_id):
        raise Forbidden("cannot interview this user")
    if _is_minor(db, newcomer_id):
        # Review safety #4/#6: a younger newcomer is never put in a room with every adult member. Other members
        # are only invited, and only those who may reach the newcomer (teen rule + blocks); the rest are left out
        # of the channel, the participant list and the video link. The admin runs the interview, as before.
        others = [m for m in members if m != admin_id and _may_reach(db, m, newcomer_id)]
        members = [admin_id, *others]
        invited = others
    else:
        invited = [m for m in members if m != admin_id and _is_minor(db, m)]
    added = [m for m in members if m not in invited] + ([newcomer_id] if asked else [])
    if not asked:
        invited.append(newcomer_id)
    real = groups.get_group(db, group_id)
    ig = groups.create_group(db, f"Interview: {_name(db, newcomer_id)} / {real.name}"[:200], admin_id, added,
                             kind="interview", meta={"for_group": group_id, "max_members": 50})
    for uid in added:
        gapi.record_origin(db, ig.id, uid, "join_request" if uid == newcomer_id else "system", admin_id, uid == newcomer_id)
    for uid in invited:
        gapi.offer_invite(db, ig.id, uid, admin_id)
    iv_id = new_id()
    jitsi = _jitsi_url(iv_id)
    groups.post_to_group(db, ig.id, f"Welcome. This is a private interview channel.\nVideo call (Jitsi): {jitsi}", topic="interview")
    iv = Interview(id=iv_id, kind="group", group_id=group_id, interview_group_id=ig.id, newcomer_id=newcomer_id, jitsi_url=jitsi,
                   conversation_id=ig.zulip_channel_id, participant_ids=list(dict.fromkeys(added)),
                   rate_due_at=utcnow() + rating_delay())
    db.add(iv)
    _add_participants(db, iv)
    db.flush()
    for uid in added:
        notify(db, uid, "group_interview", "Group interview opened", "A private interview channel is ready.", {"interview_id": iv.id})
    return iv


def on_room_joined(db: Session, interview_group_id: str, user_id: str) -> None:
    """Someone invited to an interview room accepted: only now do they take part in it (list, video link, rating)."""
    iv = db.execute(select(Interview).where(Interview.interview_group_id == interview_group_id, Interview.kind == "group")
                    .with_for_update()).scalar_one_or_none()
    if iv is None or user_id in (iv.participant_ids or []):
        return
    iv.participant_ids = [*(iv.participant_ids or []), user_id]
    db.add(InterviewParticipant(interview_id=iv.id, user_id=user_id))
    db.flush()


def open_interview(db: Session, group_id: str, newcomer_id: str) -> Interview | None:
    return db.execute(select(Interview).where(
        Interview.kind == "group", Interview.group_id == group_id, Interview.newcomer_id == newcomer_id,
        Interview.status == "open").order_by(Interview.created_at).limit(1)).scalar_one_or_none()


def decide_group_interview(db: Session, interview_id: str, admin_id: str, admit: bool) -> Interview:
    iv = db.get(Interview, interview_id)
    if iv is None or iv.kind != "group" or not iv.group_id:
        raise NotFound("interview not found")
    groups.require_group_admin(db, iv.group_id, admin_id)
    gapi = _groups_api()
    gapi.lock_group(db, iv.group_id)
    db.refresh(iv)  # another admin may have decided while we waited for the lock
    if iv.decision:
        raise Conflict("already decided")
    if admit and iv.newcomer_id and not groups.is_member(db, iv.group_id, iv.newcomer_id):
        consented = bool(iv.interview_group_id and groups.is_member(db, iv.interview_group_id, iv.newcomer_id)) \
            or gapi.has_pending_join_request(db, iv.group_id, iv.newcomer_id)
        if not consented:
            raise Conflict("the newcomer has not accepted the interview invitation yet")
    if iv.newcomer_id:
        # The join request screen's own decision: same checks, and the open join request is answered with it.
        gapi.decide_newcomer(db, iv.group_id, iv.newcomer_id, admin_id, admit)
    iv.decision = "admitted" if admit else "declined"
    iv.status = "closed"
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
