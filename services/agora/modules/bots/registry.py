"""The bots themselves: built-in ones, registering and changing third-party ones, the directory and staff review.

States of a third-party bot: active -> disabled (by its owner, or with the owner's account) -> active again; suspended
(by staff or with a ban: only staff lift it); deleted (final). Every state but active means: in no group, no
deliveries, no posts."""
from __future__ import annotations

import re
import secrets
import unicodedata
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import access, crypto, deliveries, identity, webhook
from .builtin import BUILTINS
from .models import Bot, BotDelivery, BotDm

MAX_BOTS_PER_OWNER = 5
MAX_NEW_PER_DAY = 10
MAX_COMMANDS = 10
OVERLAP_HOURS = 24
RESERVED_HANDLES = {b.handle for b in BUILTINS.values()} | {"all", "everyone", "channel", "here", "topic", "stream", "bot",
                                                            "admin", "agora", "assistant", "ai"}
_OFFICIAL = re.compile(r"\b(agora|admins?|administrators?|moderators?|official|staff|support|security|system)\b", re.IGNORECASE)
_NAME = re.compile(r"^\w[\w .,'()+&-]*$")
_COMMAND = re.compile(r"^[a-z0-9_-]{1,32}$")


# ---- built-in bots ----------------------------------------------------------------------------------------------
def ensure_builtins(db: Session) -> list[Bot]:
    """One row per built-in bot; its chat account is created after the commit (identity.py)."""
    have = {b.builtin_key: b for b in db.scalars(select(Bot).where(Bot.kind == "builtin")).all()}
    for b in BUILTINS.values():
        row = have.get(b.key)
        if row is None:
            row = Bot(owner_user_id=None, name=b.name, handle=b.handle, description=b.description, kind="builtin",
                      builtin_key=b.key, is_public=True, commands=list(b.commands))
            try:
                with db.begin_nested():
                    db.add(row)
                    db.flush()
            except IntegrityError:  # another request created it a moment ago
                row = db.scalars(select(Bot).where(Bot.builtin_key == b.key)).one()
            else:
                identity.queue_provision(db, row)
            have[b.key] = row
        elif row.description != b.description or list(row.commands or []) != list(b.commands):
            row.description, row.commands = b.description, list(b.commands)
    return [have[k] for k in BUILTINS]


def directory(db: Session) -> list[Bot]:
    builtins = ensure_builtins(db)
    rows = db.scalars(select(Bot).where(Bot.is_public.is_(True), Bot.status == "active", Bot.kind == "third_party")
                      .order_by(Bot.name, Bot.id)).all()
    return [*builtins, *(b for b in rows if access.listed(b) and access.owner_active(db, b))]


# ---- registering and changing -----------------------------------------------------------------------------------
def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9_-]+", "", name.lower().replace(" ", "-"))[:32].strip("-_")
    return s if len(s) >= 2 else ""


def _clean_name(name: str) -> str:
    name = " ".join(unicodedata.normalize("NFKC", name or "").split())
    if len(name) < 2 or not _NAME.match(name):
        raise BadRequest("use letters, numbers and spaces in the bot's name")
    if _OFFICIAL.search(name.replace("_", " ")):
        raise BadRequest("choose a name that does not look like it comes from Agora")
    _check_text(name, "that name is not allowed")
    return name


def _check_text(text: str, why: str) -> str:
    text = (text or "").strip()
    if text:
        from agora.modules.moderation.api import check_text

        if not check_text(text)[0]:
            raise BadRequest(why)
    return text


def _clean_commands(commands: list[str] | None) -> list[str]:
    out: list[str] = []
    for raw in commands or []:
        c = raw.strip().lower().lstrip("/")
        if not c:
            continue
        if not _COMMAND.match(c):
            raise BadRequest(f"\"{raw[:40]}\" cannot be a command: use letters, numbers and dashes, no spaces")
        if c not in out:
            out.append(c)
    if len(out) > MAX_COMMANDS:
        raise BadRequest(f"at most {MAX_COMMANDS} commands")
    taken = {c for b in BUILTINS.values() for c in b.commands} & set(out)
    if taken:
        raise Conflict(f"/{min(taken)} belongs to a built-in bot; choose another command")
    return out


def register_bot(db: Session, owner_id: str, name: str, webhook_url: str, description: str = "",
                 commands: list[str] | None = None, is_public: bool = False) -> tuple[Bot, str]:
    q = select(User).where(User.id == owner_id)
    if db.get_bind().dialect.name == "postgresql":  # parallel registrations cannot pass the limits together
        q = q.with_for_update()
    owner = db.scalars(q).first()
    if owner is None or owner.is_agent:
        raise Forbidden("only humans can register bots")
    mine = select(func.count()).select_from(Bot).where(Bot.owner_user_id == owner_id)
    if (db.scalar(mine.where(Bot.status != "deleted")) or 0) >= MAX_BOTS_PER_OWNER:
        raise Conflict(f"at most {MAX_BOTS_PER_OWNER} bots per person; delete one first")
    if (db.scalar(mine.where(Bot.created_at > utcnow() - timedelta(days=1))) or 0) >= MAX_NEW_PER_DAY:
        raise Conflict("you registered many bots today; try again tomorrow")
    url = webhook.validate_webhook_url(webhook_url)
    handle = _slug(name)
    if handle in RESERVED_HANDLES:
        raise Conflict("that bot name is taken")
    name = _clean_name(name)
    if not handle:
        raise BadRequest("the bot's name needs at least two letters a-z or numbers, for its @name")
    if db.scalar(select(Bot.id).where((Bot.handle == handle) | (func.lower(Bot.name) == name.lower()))):
        raise Conflict("that bot name is taken")
    secret = secrets.token_urlsafe(32)
    bot = Bot(owner_user_id=owner_id, name=name, handle=handle, kind="third_party", webhook_url=url,
              description=_check_text(description, "that description is not allowed"),
              webhook_secret_enc=crypto.encrypt(secret), commands=_clean_commands(commands), is_public=is_public)
    try:
        with db.begin_nested():
            db.add(bot)
            db.flush()
    except IntegrityError as exc:
        raise Conflict("that bot name is taken") from exc
    identity.queue_provision(db, bot)
    events.publish(db, "bots.registered", {"bot_id": bot.id, "owner_id": owner_id})
    return bot, secret


def owned_bot(db: Session, bot_id: str, owner_id: str) -> Bot:
    bot = db.get(Bot, bot_id)
    if bot is None or bot.owner_user_id != owner_id or bot.status == "deleted":
        raise NotFound("bot not found")
    return bot


def my_bots(db: Session, owner_id: str) -> list[Bot]:
    return list(db.scalars(select(Bot).where(Bot.owner_user_id == owner_id, Bot.status != "deleted")
                           .order_by(Bot.created_at)).all())


def update_bot(db: Session, bot: Bot, changes: dict[str, Any]) -> int:
    """Apply only the keys that were sent (None is "not sent"). Returns how many groups the bot was removed from."""
    from . import installs

    ch = {k: v for k, v in changes.items() if v is not None}
    status = ch.get("status")
    if status is not None and status not in ("active", "disabled"):
        raise BadRequest("a bot can be turned on or off")
    if status is not None and bot.status == "suspended":
        raise Forbidden("Agora stopped this bot; contact support")
    url = webhook.validate_webhook_url(ch["webhook_url"]) if "webhook_url" in ch else bot.webhook_url
    description = _check_text(ch["description"], "that description is not allowed") if "description" in ch else bot.description
    commands = _clean_commands(ch["commands"]) if "commands" in ch else list(bot.commands or [])
    if (url, description, commands) != (bot.webhook_url, bot.description, list(bot.commands or [])) and bot.review_state == "approved":
        bot.review_state = "not_checked"  # what staff looked at has changed
    if url != bot.webhook_url:
        bot.failure_streak = 0
    bot.webhook_url, bot.description, bot.commands = url, description, commands
    removed = 0
    if "is_public" in ch and bool(ch["is_public"]) != bot.is_public:
        bot.is_public = bool(ch["is_public"])
        if not bot.is_public:
            removed += installs.remove_everywhere(db, bot, "Its owner made it private.", only_without_owner=True)
    if status == "disabled" and bot.status == "active":
        removed += stop(db, bot, "disabled", "owner", "Its owner turned it off.")
    elif status == "active" and bot.status == "disabled":
        if not access.owner_active(db, bot):
            raise Forbidden("your account must be active")
        bot.status, bot.status_reason = "active", ""
    db.flush()
    return removed


def rotate_secret(db: Session, bot: Bot, overlap_hours: int = OVERLAP_HOURS) -> str:
    """A new secret. The old one stays valid next to it for `overlap_hours` (0: it stops now)."""
    secret = secrets.token_urlsafe(32)
    now = utcnow()
    if overlap_hours > 0:
        bot.webhook_secret_prev_enc, bot.webhook_secret_prev_until = bot.webhook_secret_enc, now + timedelta(hours=overlap_hours)
    else:
        bot.webhook_secret_prev_enc = bot.webhook_secret_prev_until = None
    bot.webhook_secret_enc, bot.secret_rotated_at = crypto.encrypt(secret), now
    db.flush()
    return secret


def stop(db: Session, bot: Bot, status: str, reason: str, why: str) -> int:
    """Leave `active`: out of every group, waiting deliveries cancelled. Returns how many groups it was in."""
    from . import installs

    bot.status, bot.status_reason = status, reason
    n = installs.remove_everywhere(db, bot, why)
    deliveries.cancel(db, bot_id=bot.id)
    db.flush()
    return n


def delete_bot(db: Session, bot: Bot, why: str = "Its owner deleted it.") -> int:
    """Final. Secrets, address, conversations and log go; an empty row keeps ids in old records meaningful."""
    if bot.status == "deleted":
        return 0
    n = stop(db, bot, "deleted", "", why)
    db.execute(delete(BotDm).where(BotDm.bot_id == bot.id))
    db.execute(delete(BotDelivery).where(BotDelivery.bot_id == bot.id))
    bot.webhook_url = bot.webhook_secret_enc = bot.webhook_secret_prev_enc = bot.webhook_secret_prev_until = None
    bot.api_key_enc = None
    bot.is_public, bot.commands, bot.description, bot.name = False, [], "", "Deleted bot"
    bot.handle = f"x-{bot.id}"[:40]  # the name is free again
    db.flush()
    identity.queue_retire(db, bot)
    events.publish(db, "bots.removed", {"bot_id": bot.id})
    return n


# ---- staff ------------------------------------------------------------------------------------------------------
def review_list(db: Session) -> list[Bot]:
    rows = db.scalars(select(Bot).where(Bot.kind == "third_party", Bot.status != "deleted",
                                        Bot.is_public.is_(True) | (Bot.status == "suspended"))).all()
    return sorted(rows, key=lambda b: (b.review_state != "not_checked", b.created_at))


def _third_party(db: Session, bot_id: str) -> Bot:
    bot = db.get(Bot, bot_id)
    if bot is None or bot.kind != "third_party" or bot.status == "deleted":
        raise NotFound("bot not found")
    return bot


def _tell_owner(db: Session, bot: Bot, title: str, note: str = "") -> None:
    if bot.owner_user_id:
        notify(db, bot.owner_user_id, "bots.status", title, note.strip(), {"bot_id": bot.id})


def review(db: Session, bot_id: str, decision: str, note: str, by: str) -> Bot:
    from . import installs

    bot = _third_party(db, bot_id)
    if bot.owner_user_id == by:
        raise Forbidden("someone else has to check your own bot")
    if bot.review_state != decision:
        bot.review_state = decision
        if decision == "rejected":
            installs.remove_everywhere(db, bot, "Agora did not accept it for the directory.", only_without_owner=True)
        _tell_owner(db, bot, f"{bot.name} was checked by Agora" if decision == "approved"
                    else f"{bot.name} was not accepted for the directory", note)
        events.publish(db, "bots.reviewed", {"bot_id": bot.id, "decision": decision, "by_id": by})
    db.flush()
    return bot


def suspend(db: Session, bot_id: str, reason: str, by: str) -> Bot:
    bot = _third_party(db, bot_id)
    if bot.status != "suspended" or bot.status_reason != "staff":
        stop(db, bot, "suspended", "staff", "Agora stopped this bot.")
        _tell_owner(db, bot, f"Agora stopped {bot.name}", reason)
        events.publish(db, "bots.suspended", {"bot_id": bot.id, "by_id": by})
    return bot


def unsuspend(db: Session, bot_id: str, by: str) -> Bot:
    bot = _third_party(db, bot_id)
    if bot.owner_user_id == by:
        raise Forbidden("someone else has to release your own bot")
    if bot.status == "suspended":
        bot.status, bot.status_reason = "disabled", ""
        db.flush()
        _tell_owner(db, bot, f"You can turn {bot.name} on again")
        events.publish(db, "bots.unsuspended", {"bot_id": bot.id, "by_id": by})
    return bot
