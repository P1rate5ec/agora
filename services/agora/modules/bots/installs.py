"""Bots in groups: adding, settings, removing, and each member's own choice about their ordinary messages."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events
from agora.core import groups as core
from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.models import Group
from agora.core.notify import notify

from . import access, deliveries, identity, registry, schema, views
from .models import Bot, BotInstall, BotShare

MAX_INSTALLS_PER_GROUP = 10


def _lock_group(db: Session, group_id: str) -> None:
    if db.get_bind().dialect.name == "postgresql":  # two admins adding at once cannot pass the limit together
        db.execute(select(Group.id).where(Group.id == group_id).with_for_update())


def _find(db: Session, group_id: str, admin_id: str, bot_id: str | None, builtin_key: str | None) -> Bot:
    registry.ensure_builtins(db)
    bot = db.scalar(select(Bot).where(Bot.builtin_key == builtin_key)) if builtin_key else db.get(Bot, bot_id or "")
    if bot is None or bot.status != "active" or not access.owner_active(db, bot):
        raise NotFound("bot not found")
    if bot.kind == "third_party":
        # private bots can only be added to groups their owner is in
        if not (access.listed(bot) or core.is_member(db, group_id, bot.owner_user_id or "")):
            raise NotFound("bot not found")
        if bot.owner_user_id != admin_id and access.blocked(db, admin_id, bot.owner_user_id or ""):
            raise NotFound("bot not found")
    return bot


def install(db: Session, group_id: str, admin_id: str, bot_id: str | None, builtin_key: str | None,
            config: dict[str, Any] | None = None) -> BotInstall:
    core.require_group_admin(db, group_id, admin_id)
    _lock_group(db, group_id)
    group = core.get_group(db, group_id)
    if group.status == "archived":
        raise Conflict("this group is archived")
    bot = _find(db, group_id, admin_id, bot_id, builtin_key)
    if bot.kind == "third_party" and group.ai_policy == "humans_only":
        raise Forbidden("this group is for humans only, and third-party bots may use AI")
    if access.install_of(db, group_id, bot.id) is not None:
        raise Conflict("this bot is already in the group")
    n = db.scalar(select(func.count()).select_from(BotInstall).where(BotInstall.group_id == group_id)) or 0
    if n >= MAX_INSTALLS_PER_GROUP:
        raise Conflict(f"a group can have at most {MAX_INSTALLS_PER_GROUP} bots")
    inst = BotInstall(group_id=group_id, bot_id=bot.id, installed_by=admin_id,
                      config=schema.clean(views.settings_of(bot), config), state={})
    try:
        with db.begin_nested():
            db.add(inst)
            db.flush()
    except IntegrityError as exc:
        raise Conflict("this bot is already in the group") from exc
    identity.queue_channel_sync(db, group_id, bot.id)
    events.publish(db, "bots.installed", {"group_id": group_id, "bot_id": bot.id, "installed_by": admin_id})
    if bot.kind == "third_party":
        _tell_members(db, group, bot, admin_id, bool(inst.config.get("receive_all")))
    return inst


def _tell_members(db: Session, group: Group, bot: Bot, actor_id: str, all_messages: bool, added: bool = True) -> None:
    first = (f"It is not run by Agora. It gets messages that start with @{bot.handle} or one of its commands. "
             if added else "")
    more = "It gets your other messages only if you allow it on the group's page." if all_messages else ""
    title = f"{bot.name} was added to {group.name}" if added else f"{bot.name} in {group.name} asks for more messages"
    for uid in core.member_ids(db, group.id, humans_only=True):
        if uid != actor_id:
            notify(db, uid, "bots.installed", title, (first + more).strip(), {"group_id": group.id, "bot_id": bot.id})


def _installed(db: Session, group_id: str, bot_id: str) -> tuple[BotInstall, Bot]:
    inst, bot = access.install_of(db, group_id, bot_id), db.get(Bot, bot_id)
    if inst is None or bot is None:
        raise NotFound("this bot is not in the group")
    return inst, bot


def configure(db: Session, group_id: str, admin_id: str, bot_id: str, changes: dict[str, Any]) -> BotInstall:
    """Only the keys in `changes` are touched; None sets one back to its default."""
    core.require_group_admin(db, group_id, admin_id)
    inst, bot = _installed(db, group_id, bot_id)
    before = bool((inst.config or {}).get("receive_all"))
    inst.config = schema.clean(views.settings_of(bot), changes, inst.config)
    after = bool(inst.config.get("receive_all"))
    if before and not after:  # turned on again later, everyone is asked again
        db.execute(delete(BotShare).where(BotShare.group_id == group_id, BotShare.bot_id == bot_id))
    db.flush()
    if bot.kind == "third_party" and after and not before:
        _tell_members(db, core.get_group(db, group_id), bot, admin_id, True, added=False)
    return inst


def set_sharing(db: Session, group_id: str, user_id: str, bot_id: str, allow: bool) -> BotInstall:
    core.require_member(db, group_id, user_id)
    inst, bot = _installed(db, group_id, bot_id)
    if allow and not (bot.kind == "third_party" and (inst.config or {}).get("receive_all")):
        raise Conflict("this bot does not ask for ordinary messages")
    have = access.shares(db, group_id, bot_id, user_id)
    if allow and not have:
        try:
            with db.begin_nested():
                db.add(BotShare(group_id=group_id, bot_id=bot_id, user_id=user_id))
                db.flush()
        except IntegrityError:
            pass  # stored by a parallel request
    elif not allow:
        db.execute(delete(BotShare).where(BotShare.group_id == group_id, BotShare.bot_id == bot_id,
                                          BotShare.user_id == user_id))
        deliveries.cancel(db, bot_id=bot_id, group_id=group_id, user_id=user_id, trigger="all_messages")
    db.flush()
    return inst


def remove(db: Session, inst: BotInstall) -> None:
    """Take one bot out of one group: settings, members' choices and waiting messages go, and its chat account leaves
    the channel."""
    group_id, bot_id = inst.group_id, inst.bot_id
    db.delete(inst)
    db.execute(delete(BotShare).where(BotShare.group_id == group_id, BotShare.bot_id == bot_id))
    deliveries.cancel(db, bot_id=bot_id, group_id=group_id)
    identity.queue_channel_sync(db, group_id, bot_id)
    events.publish(db, "bots.uninstalled", {"group_id": group_id, "bot_id": bot_id})


def uninstall(db: Session, group_id: str, admin_id: str, bot_id: str) -> None:
    core.require_group_admin(db, group_id, admin_id)
    inst = access.install_of(db, group_id, bot_id)
    if inst is None:
        raise NotFound("this bot is not in the group")
    remove(db, inst)


def remove_everywhere(db: Session, bot: Bot, why: str, only_without_owner: bool = False) -> int:
    """Remove a bot from all its groups (or those its owner is not in) and tell their admins. Returns how many."""
    n = 0
    for inst in db.scalars(select(BotInstall).where(BotInstall.bot_id == bot.id)).all():
        if only_without_owner and core.is_member(db, inst.group_id, bot.owner_user_id or ""):
            continue
        group = db.get(Group, inst.group_id)
        remove(db, inst)
        n += 1
        if group is not None:
            tell_admins(db, group, bot, why)
    return n


def tell_admins(db: Session, group: Group, bot: Bot, why: str) -> None:
    from agora.core.models import GroupMember

    admins = db.scalars(select(GroupMember.user_id).where(
        GroupMember.group_id == group.id, GroupMember.role == "admin", GroupMember.left_at.is_(None))).all()
    for uid in admins:
        if uid != bot.owner_user_id:
            notify(db, uid, "bots.removed", f"{bot.name} was removed from {group.name}", why,
                   {"group_id": group.id, "bot_id": bot.id})


def list_for(db: Session, group_id: str, viewer_id: str) -> list[dict[str, Any]]:
    core.require_member(db, group_id, viewer_id)
    return [views.installed_view(db, i, b, viewer_id) for i, b in views.installs_in(db, group_id)]
