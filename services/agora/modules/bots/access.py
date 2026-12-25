"""Who may use a bot, and whether a bot may be sent anything right now. Every path asks here, twice: when a message
arrives and again right before it leaves (the state may have changed while it waited)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core.models import Group, User

from .models import Bot, BotDelivery, BotDm, BotInstall, BotShare


def blocked(db: Session, a: str, b: str) -> bool:
    from agora.modules.moderation.api import is_blocked

    return bool(is_blocked(db, a, b))


def agents_paused(db: Session) -> bool:
    """Operator kill switch "agents" (tripwire): no message leaves for a third-party bot while it is on."""
    try:
        from agora.modules.tripwire import api as tw
    except ImportError:
        return False
    return bool(tw.switch_on(db, "agents"))


def owner_active(db: Session, bot: Bot) -> bool:
    """A third-party bot runs only while the person answerable for it has a working account."""
    if bot.kind == "builtin":
        return True
    owner = db.get(User, bot.owner_user_id or "")
    return owner is not None and owner.status == "active" and not owner.is_agent


def listed(bot: Bot) -> bool:
    """Offered to everyone (the directory). A bot Agora staff turned down counts as private."""
    return bot.status == "active" and (bot.kind == "builtin" or (bot.is_public and bot.review_state != "rejected"))


def install_of(db: Session, group_id: str, bot_id: str) -> BotInstall | None:
    return db.scalar(select(BotInstall).where(BotInstall.group_id == group_id, BotInstall.bot_id == bot_id))


def allowed_in_group(db: Session, bot: Bot, group: Group | None) -> bool:
    """May this bot work in the group at all? Third-party bots: never in a humans-only group, only while the owner's
    account works, and a private one only while its owner is in the group."""
    if group is None or group.status == "archived" or bot.status != "active":
        return False
    if bot.kind == "builtin":
        return True
    if group.ai_policy == "humans_only" or not owner_active(db, bot):
        return False
    return listed(bot) or core.is_member(db, group.id, bot.owner_user_id or "")


def can_use(db: Session, user_id: str, bot: Bot) -> bool:
    """The same visibility as elsewhere: a listed bot, the member's own bot, or a bot working in a group the member
    belongs to. Never a bot whose owner is blocked either way or gone, never one that is not active."""
    if bot.status != "active" or not owner_active(db, bot):
        return False
    if bot.owner_user_id and bot.owner_user_id != user_id and blocked(db, user_id, bot.owner_user_id):
        return False
    if listed(bot) or bot.owner_user_id == user_id:
        return True
    gids = db.scalars(select(BotInstall.group_id).where(BotInstall.bot_id == bot.id)).all()
    return any(core.is_member(db, gid, user_id) and allowed_in_group(db, bot, db.get(Group, gid)) for gid in gids)


def shares(db: Session, group_id: str, bot_id: str, user_id: str) -> bool:
    return db.scalar(select(BotShare.id).where(BotShare.group_id == group_id, BotShare.bot_id == bot_id,
                                               BotShare.user_id == user_id)) is not None


def may_receive(db: Session, bot: Bot | None, row: BotDelivery) -> bool:
    """The rule for every waiting delivery."""
    if bot is None or bot.kind != "third_party" or bot.status != "active" or not bot.webhook_url:
        return False
    if not owner_active(db, bot) or agents_paused(db):
        return False
    if row.trigger == "test":
        return True
    sender = db.get(User, row.user_id or "")
    if sender is None or sender.status != "active" or sender.is_agent:
        return False
    if row.trigger == "direct_message":
        dm = db.get(BotDm, row.dm_id or "")
        return dm is not None and dm.user_id == sender.id and can_use(db, sender.id, bot)
    if not row.group_id or not allowed_in_group(db, bot, db.get(Group, row.group_id)):
        return False
    inst = install_of(db, row.group_id, bot.id)
    if inst is None or not core.is_member(db, row.group_id, sender.id):
        return False
    if bot.owner_user_id != sender.id and blocked(db, sender.id, bot.owner_user_id or ""):
        return False
    if row.trigger == "all_messages":
        return bool((inst.config or {}).get("receive_all")) and shares(db, row.group_id, bot.id, sender.id)
    return True
