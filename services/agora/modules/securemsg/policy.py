"""Limits, who may reach whom, locks, rate limits and refusals shared by the securemsg parts."""
from __future__ import annotations

import base64
import os
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from agora.core.models import User

from . import protocol
from .models import JOINED, SecuremsgGroup, SecuremsgGroupMember

OPENPGP = "openpgp"
SUITES = (protocol.SUITE, OPENPGP)
DEFAULT_SUITE = OPENPGP
MAX_DEVICES = 10
MAX_DEVICE_NAME = 40
MAX_GROUP_MEMBERS = 10
MAX_DELIVERIES = 100
MAX_CIPHERTEXT = 400_000  # the largest pad bucket (262144 bytes) in base64, plus a session key per device
MAX_PGP_KEY = 64_000
PAGE_ITEMS, PAGE_BYTES = 100, 2_000_000
# Waiting mail, per recipient device: in all, and from any one sender.
DEVICE_ITEMS, DEVICE_BYTES = 2000, 60_000_000
SENDER_ITEMS, SENDER_BYTES = 300, 12_000_000


class Rejected(ValueError):
    """A refusal with a stable code and a sentence the app may show."""

    def __init__(self, code: str, message: str, status: int = 422, **extra: Any) -> None:
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra

    def http(self) -> HTTPException:
        return HTTPException(self.status, detail={"code": self.code, "message": self.message, **self.extra})


def _env_int(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(os.environ.get(name, "") or default)))
    except ValueError:
        return default


def retention_days() -> int:
    return _env_int("AGORA_SECUREMSG_RETENTION_DAYS", 14, 1, 30)


def recovery_wait_hours() -> int:
    """How long a member's other devices have to refuse a recovery."""
    return _env_int("AGORA_SECUREMSG_RECOVERY_HOURS", 24, 1, 168)


def pq_enabled() -> bool:
    """The built-in post-quantum suite is off unless AGORA_SECUREMSG_PQ=1 (OpenPGP is the live mode)."""
    return os.environ.get("AGORA_SECUREMSG_PQ", "0") == "1"


def enabled_suites() -> tuple[str, ...]:
    return SUITES if pq_enabled() else (DEFAULT_SUITE,)


# ---------------------------------------------------------------- other modules
def moderation() -> Any | None:
    try:
        from agora.modules.moderation import api
    except Exception:  # noqa: BLE001 - module missing: callers fail closed
        return None
    return api


def _is_connected(db: Session, a: str, b: str) -> bool:
    try:
        from agora.modules.requests import api
    except Exception:  # noqa: BLE001 - module missing: fail closed
        return False
    return bool(api.are_connected(db, a, b))


# ---------------------------------------------------------------- who may talk to whom
def reachable(db: Session, a: str, b: str) -> bool:
    """Neither blocked the other, both accounts are in good standing, and the rule for younger members holds.
    Evaluated when mail is sent and again when it is fetched. Fails closed."""
    if a == b:
        return True
    mod = moderation()
    return mod is not None and not mod.is_blocked(db, a, b) and bool(mod.may_reach(db, a, b))


def may_contact(db: Session, sender: str, recipient: str) -> bool:
    """Self; or reachable, and connected or together in a group that is not self-join (discuss groups do not count)."""
    if sender == recipient:
        return True
    return reachable(db, sender, recipient) and (
        _is_connected(db, sender, recipient) or bool(moderation().share_group(db, sender, recipient)))


def group_state(db: Session, conv: str, user_id: str) -> str | None:
    return db.scalar(select(SecuremsgGroupMember.state).where(
        SecuremsgGroupMember.conv_id == conv, SecuremsgGroupMember.user_id == user_id))


def is_group(db: Session, conv: str) -> bool:
    return db.get(SecuremsgGroup, conv) is not None


def may_message(db: Session, sender: str, recipient: str, conv: str | None) -> bool:
    """In a secure group: both accepted it, and they may reach each other. Elsewhere: the ordinary contact rule."""
    if conv is not None and is_group(db, conv):
        return (group_state(db, conv, sender) == JOINED and group_state(db, conv, recipient) == JOINED
                and reachable(db, sender, recipient))
    return may_contact(db, sender, recipient)


def names(db: Session, user_ids: Any) -> dict[str, str]:
    ids = {u for u in user_ids if u}
    rows = db.execute(select(User.id, User.display_name).where(User.id.in_(ids))).all() if ids else []
    return {uid: name or "Agora member" for uid, name in rows}


def new_conv_id() -> str:
    return base64.urlsafe_b64encode(os.urandom(18)).decode()


# ---------------------------------------------------------------- locks and rate limits
def lock(db: Session, key: str) -> None:
    """Serialize a check-then-write on `key` until this transaction ends (Postgres; SQLite serializes writers)."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"securemsg:{key}"})


def limit(db: Session, user_id: str, action: str, times: int, seconds: int) -> None:
    mod = moderation()
    if mod is None or not mod.allow_action(db, user_id, f"securemsg.{action}", times, seconds):
        raise Rejected("slow_down", "You are doing this a lot. Wait a while and try again.", 429)
