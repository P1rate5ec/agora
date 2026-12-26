"""What the API shows about bots. All text is ready to show; secrets, keys and internal codes never appear."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core.ids import utcnow
from agora.core.models import Group, User

from . import access, deliveries, schema
from .builtin import BUILTINS
from .dispatch import installs_in
from .models import Bot, BotInstall
from .posting import aware

THIRD_PARTY_SETTINGS = (
    schema.Field("receive_all", "Let it receive ordinary messages", "boolean",
                 "Off: it gets only messages written to it. On: it also gets the messages of each member who allows it. "
                 "Every member decides for themselves.", False),)
STATUS = {"active": "On", "disabled": "Off", "suspended": "Stopped by Agora", "deleted": "Deleted"}
REVIEW = {"not_checked": "Not checked by Agora", "approved": "Checked by Agora", "rejected": "Not accepted for the directory"}
REASONS = {"staff": "Agora stopped this bot. Contact support if you think this is a mistake.",
           "owner_banned": "This bot was stopped together with your account.",
           "owner_inactive": "This bot was turned off when your account was deactivated. You can turn it on again."}
WARNING = "Not run by Agora. Messages it gets are sent to its owner's server and may be kept there or given to an AI."


def settings_of(bot: Bot) -> tuple[schema.Field, ...]:
    return BUILTINS[bot.builtin_key or ""].settings if bot.kind == "builtin" else THIRD_PARTY_SETTINGS


def permissions(bot: Bot, config: dict[str, Any] | None = None, group: Group | None = None) -> dict[str, Any]:
    """"What this bot can see" and "what it can do", for the page where it is added and the group's page."""
    if bot.kind == "builtin":
        impl = BUILTINS[bot.builtin_key or ""]
        return {"sees": list(impl.sees), "does": list(impl.does), "warning": None}
    cmds = [f"/{c}" for c in (bot.commands or [])]
    sees = [f"Messages that start with @{bot.handle}" + (f" or {', '.join(cmds)}" if cmds else "")
            + ", with the writer's name, the topic and the group's name"]
    if config is None:
        sees.append("Other messages only if a group admin turns that on, and only from members who allow it")
    elif config.get("receive_all"):
        sees.append("All new messages of members who allowed it")
    sees.append("Direct messages people send it. It cannot see earlier messages, files or the member list")
    can_post = group is None or group.ai_policy == "post"
    does = ["Replies in the chat, marked as a third-party bot" if can_post
            else "Listens only: this group does not let AI and third-party bots post"]
    return {"sees": sees, "does": does, "warning": WARNING}


def _help(bot: Bot) -> list[dict[str, str]]:
    if bot.kind == "builtin":
        return [{"command": c, "text": t} for c, t in BUILTINS[bot.builtin_key or ""].help]
    return [{"command": f"@{bot.handle} your message", "text": "Sends the message to this bot"},
            *({"command": f"/{c}", "text": ""} for c in (bot.commands or []))]


def bot_view(bot: Bot, with_secret: str | None = None) -> dict[str, Any]:
    builtin = bot.kind == "builtin"
    state = "agora" if builtin else bot.review_state
    d: dict[str, Any] = {
        "id": bot.id, "name": bot.name, "handle": bot.handle, "description": bot.description, "kind": bot.kind,
        "label": "Agora built-in bot" if builtin else "Third-party bot (not run by Agora)",
        "commands": bot.commands or [], "is_public": bot.is_public, "status": bot.status,
        "status_label": STATUS.get(bot.status, "Off"),
        "review": {"state": state, "label": "Made by Agora" if builtin else REVIEW.get(state, REVIEW["not_checked"])},
        "permissions": permissions(bot), "settings_schema": [f.view() for f in settings_of(bot)], "help": _help(bot)}
    if with_secret:
        d["webhook_secret"] = with_secret  # shown once
    return d


def _iso(dt: Any) -> str | None:
    d = aware(dt)
    return d.isoformat() if d else None


def groups_count(db: Session, bot: Bot) -> int:
    return int(db.scalar(select(func.count()).select_from(BotInstall).where(BotInstall.bot_id == bot.id)) or 0)


def owned_view(db: Session, bot: Bot, with_secret: str | None = None) -> dict[str, Any]:
    until = aware(bot.webhook_secret_prev_until)
    return {**bot_view(bot, with_secret), "webhook_url": bot.webhook_url, "groups_count": groups_count(db, bot),
            "secret_rotated_at": _iso(bot.secret_rotated_at),
            "old_secret_valid_until": until.isoformat() if until and until > utcnow() else None,
            "delivery_health": deliveries.health(db, bot), "can_enable": bot.status == "disabled",
            "status_reason": REASONS.get(bot.status_reason) if bot.status != "active" else None}


def staff_view(db: Session, bot: Bot) -> dict[str, Any]:
    owner = db.get(User, bot.owner_user_id or "")
    return {**bot_view(bot), "owner_name": owner.display_name if owner else "", "groups_count": groups_count(db, bot),
            "webhook_host": urlparse(bot.webhook_url or "").hostname, "created_at": _iso(bot.created_at)}


def _paused(db: Session, bot: Bot, group: Group) -> str | None:
    if group.status == "archived":
        return "The group is archived."
    if bot.kind == "builtin" or access.allowed_in_group(db, bot, group):
        return None
    if group.ai_policy == "humans_only":
        return "Paused: this group is for humans only, so third-party bots get nothing."
    return "Paused: the person who runs this bot is not available."


def installed_view(db: Session, inst: BotInstall, bot: Bot, viewer_id: str) -> dict[str, Any]:
    group = core.get_group(db, inst.group_id)
    fields, config = settings_of(bot), inst.config or {}
    taken: set[str] = set()
    for other, b in installs_in(db, inst.group_id):
        if other.id == inst.id:
            break
        taken |= set(b.commands or [])
    by = db.get(User, inst.installed_by or "")
    me = core.membership(db, inst.group_id, viewer_id)
    return {**bot_view(bot), "permissions": permissions(bot, config, group), "config": config,
            "config_labels": schema.labels(fields, config), "installed_at": _iso(inst.created_at),
            "installed_by": by.display_name if by and by.status == "active" else None,
            "can_manage": bool(me and me.role == "admin"), "paused": _paused(db, bot, group),
            "shadowed_commands": sorted(taken & set(bot.commands or [])),
            "shares_all_messages": bool(bot.kind == "third_party" and config.get("receive_all")),
            "my_messages_shared": access.shares(db, inst.group_id, bot.id, viewer_id)}
