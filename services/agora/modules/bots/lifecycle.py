"""What happens to bots when people, groups or settings change, and a member's own data (export, erasure).

The handlers are state-based and safe to repeat. They are the tidy-up; the rule itself is in `access.py`, which looks
at the owner, the group and the install again for every single message."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core.models import Group, User

from . import access, deliveries, identity, installs, registry
from .deliveries import _iso
from .models import Bot, BotDm, BotInstall, BotShare, SkillEntry, SkillSwap


def owner_inactive(db: Session, user_id: str) -> None:
    """Deactivated: the bots are turned off and leave every group; the owner may turn them on again later."""
    user = db.get(User, user_id)
    if user is not None and user.status == "active":
        return  # already back
    for bot in db.scalars(select(Bot).where(Bot.owner_user_id == user_id, Bot.status == "active")).all():
        registry.stop(db, bot, "disabled", "owner_inactive", "The person who runs it is not available.")
    deliveries.cancel(db, user_id=user_id)


def owner_banned(db: Session, user_id: str) -> None:
    user = db.get(User, user_id)
    if user is not None and user.status == "active":
        return
    for bot in db.scalars(select(Bot).where(Bot.owner_user_id == user_id, Bot.status.in_(("active", "disabled")))).all():
        registry.stop(db, bot, "suspended", "owner_banned", "The person who runs it is not available.")
    deliveries.cancel(db, user_id=user_id)


def owner_unbanned(db: Session, user_id: str) -> None:
    """The owner may turn the bots on again; what staff stopped on its own stays stopped."""
    for bot in db.scalars(select(Bot).where(Bot.owner_user_id == user_id, Bot.status == "suspended",
                                            Bot.status_reason == "owner_banned")).all():
        bot.status, bot.status_reason = "disabled", ""
    db.flush()


def member_left(db: Session, group_id: str, user_id: str) -> None:
    """Someone left a group: their private bots leave with them, and what they told the group's bots goes."""
    if core.is_member(db, group_id, user_id):
        return
    group = db.get(Group, group_id)
    rows = db.execute(select(BotInstall, Bot).join(Bot, Bot.id == BotInstall.bot_id).where(
        BotInstall.group_id == group_id, Bot.owner_user_id == user_id)).all()
    for inst, bot in rows:
        if not access.listed(bot):
            installs.remove(db, inst)
            if group is not None:
                installs.tell_admins(db, group, bot, "The person who runs it left the group.")
    db.execute(delete(BotShare).where(BotShare.group_id == group_id, BotShare.user_id == user_id))
    db.execute(delete(SkillEntry).where(SkillEntry.group_id == group_id, SkillEntry.user_id == user_id))
    db.execute(delete(SkillSwap).where(SkillSwap.group_id == group_id, SkillSwap.status != "done",
                                       or_(SkillSwap.teacher_id == user_id, SkillSwap.learner_id == user_id)))
    deliveries.cancel(db, group_id=group_id, user_id=user_id)


def group_changed(db: Session, group_id: str) -> None:
    """AI setting changed, archived, or its channel is ready: bot accounts join or leave the channel to match, and
    nothing keeps waiting for a bot the group no longer allows."""
    group = db.get(Group, group_id)
    if group is None:
        return
    for inst, bot in db.execute(select(BotInstall, Bot).join(Bot, Bot.id == BotInstall.bot_id)
                                .where(BotInstall.group_id == group_id)).all():
        identity.queue_channel_sync(db, group_id, bot.id)
        if not access.allowed_in_group(db, bot, group):
            deliveries.cancel(db, bot_id=inst.bot_id, group_id=group_id)


def erase_user(db: Session, user_id: str) -> None:
    for bot in db.scalars(select(Bot).where(Bot.owner_user_id == user_id)).all():
        registry.delete_bot(db, bot, "The person who ran it left Agora.")
        bot.owner_user_id = None
    deliveries.cancel(db, user_id=user_id)
    for model in (BotShare, BotDm, SkillEntry):
        db.execute(delete(model).where(model.user_id == user_id))
    db.execute(delete(SkillSwap).where(or_(SkillSwap.teacher_id == user_id, (SkillSwap.learner_id == user_id)
                                           & (SkillSwap.status != "done"))))
    # A finished lesson still counts for its teacher, without saying who learned.
    db.execute(update(SkillSwap).where(SkillSwap.learner_id == user_id).values(learner_id="")
               .execution_options(synchronize_session="fetch"))
    db.execute(update(BotInstall).where(BotInstall.installed_by == user_id).values(installed_by="")
               .execution_options(synchronize_session="fetch"))
    for inst in _reading_installs(db):
        poll = (inst.state or {}).get("poll") or {}
        if user_id in (poll.get("votes") or {}) or poll.get("proposer") == user_id:
            votes = {k: v for k, v in (poll.get("votes") or {}).items() if k != user_id}
            inst.state = {**inst.state, "poll": {**poll, "votes": votes, "proposer": ""
                                                 if poll.get("proposer") == user_id else poll.get("proposer")}}
    db.flush()


def _reading_installs(db: Session) -> list[BotInstall]:
    return list(db.scalars(select(BotInstall).join(Bot, Bot.id == BotInstall.bot_id)
                           .where(Bot.builtin_key == "reading_group")).all())


def export_user(db: Session, user_id: str) -> dict[str, Any]:
    """Everything bots hold about a member. Never secrets or keys."""
    votes = []
    for inst in _reading_installs(db):
        poll = (inst.state or {}).get("poll") or {}
        if user_id in (poll.get("votes") or {}) or poll.get("proposer") == user_id:
            n = (poll.get("votes") or {}).get(user_id)
            votes.append({"group_id": inst.group_id, "topic": poll.get("topic"), "proposed_by_me": poll.get("proposer") == user_id,
                          "my_vote": poll["options"][n] if isinstance(n, int) and n < len(poll.get("options", [])) else None})
    dms = db.execute(select(BotDm, Bot).join(Bot, Bot.id == BotDm.bot_id).where(BotDm.user_id == user_id)).all()
    added = db.execute(select(BotInstall, Bot).join(Bot, Bot.id == BotInstall.bot_id)
                       .where(BotInstall.installed_by == user_id)).all()
    shared = db.execute(select(BotShare, Bot).join(Bot, Bot.id == BotShare.bot_id).where(BotShare.user_id == user_id)).all()
    skills = db.scalars(select(SkillEntry).where(SkillEntry.user_id == user_id)).all()
    swaps = db.scalars(select(SkillSwap).where(or_(SkillSwap.teacher_id == user_id, SkillSwap.learner_id == user_id))).all()
    return {
        "my_bots": [{"id": b.id, "name": b.name, "handle": b.handle, "description": b.description, "webhook_url": b.webhook_url,
                     "commands": b.commands, "is_public": b.is_public, "status": b.status, "review": b.review_state,
                     "created_at": _iso(b.created_at)} for b in registry.my_bots(db, user_id)],
        "bots_i_added": [{"group_id": i.group_id, "bot": b.name, "settings": i.config, "at": _iso(i.created_at)} for i, b in added],
        "bots_that_get_my_messages": [{"group_id": s.group_id, "bot": b.name, "since": _iso(s.created_at)} for s, b in shared],
        "bot_conversations": [{"bot": b.name, "since": _iso(d.created_at)} for d, b in dms],
        "skills": [{"group_id": s.group_id, "kind": s.kind, "skill": s.skill} for s in skills],
        "lessons": [{"group_id": s.group_id, "skill": s.skill, "role": "teacher" if s.teacher_id == user_id else "learner",
                     "status": s.status, "scheduled_at": _iso(s.scheduled_at)} for s in swaps],
        "reading_groups": votes}
