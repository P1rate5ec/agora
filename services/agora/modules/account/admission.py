"""Who may become a member: the admission mode, the member limit, and the record of who was let in (README "Admission").

Every way into Agora goes through the one-time check `POST /v1/account/confirm-age` (core auth lets an unchecked
account reach nothing else), so that is where admission is enforced. Signing in, or registering at the sign-in server,
gives no access by itself. Callers own the transaction (flush only).

- Mode, AGORA_ADMISSION_MODE: `invite` (a valid invite code is needed), `open` (anyone who signs in) or `paused` (nobody
  new). Unset: `invite` in production, `open` in dev and test. A value that is none of these means `invite`, so a typo
  can only make Agora stricter; staff see it as a problem.
- Limit, AGORA_MEMBER_LIMIT: the most members Agora may have. Unset, empty or 0: no limit. Not a number: nobody new is
  admitted until it is fixed (staff see it as a problem).
- Staff pause: the kill switch `signups` (tripwire), which works at once and without a deploy.
- Admitted once is admitted for good. The `account_admissions` row survives a staff reset of the age check and an age
  hold, and migration d7a3f9c1e5b2 wrote one for every account that had passed the check before. An account whose
  check is passed counts as admitted without a row (a server still running the previous release wrote none).
- Staff (admin or moderator with their two-step sign-in, or `users.is_admin`) need no invite and are not stopped by the
  limit or a pause: roles are only given out by hand at the sign-in server, and the first admin has nobody to invite
  them. They do count as members.
- Races, on Postgres: the caller holds the member's own row lock (agegate.confirm_age), the last place is decided
  under a transaction-scoped advisory lock with the count read after it, and an invite is used up by one conditional
  UPDATE. SQLite serializes writers.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, exists, func, or_, select, text
from sqlalchemy.orm import Session

from agora.core.config import get_settings
from agora.core.models import User

from .models import AccountAdmission, AccountAgeHold

INVITE, OPEN, PAUSED = "invite", "open", "paused"
MODES = (INVITE, OPEN, PAUSED)
SWITCH = "signups"
# What a person without a place sees; `code` lets the web and phone show the right screen.
REFUSALS = {
    "invite_required": "Agora is invite-only for now. Enter your invite code, or join the waitlist.",
    # One answer for a wrong, used, revoked and expired code: it must not tell which.
    "invite_invalid": "This invite does not work. It may have expired or been used already. Check the code, or ask for a new invite.",
    "paused": "Agora is not taking new members right now. Your invite, if you have one, is not used up. Please try again later.",
    "full": "Agora is full right now. Your invite, if you have one, is not used up. Please try again later.",
}


@dataclass
class Entry:
    """What a person brings to the check: their invite code, and whether their sign-in carries a staff role."""

    invite_code: str | None = None
    terms_version: str | None = None
    staff: bool = False


class NotAdmitted(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code, self.detail = code, REFUSALS[code]


def configured_mode() -> str:
    raw = os.environ.get("AGORA_ADMISSION_MODE", "").strip().lower()
    if not raw:
        return INVITE if get_settings().is_production else OPEN
    return raw if raw in MODES else INVITE


def member_limit() -> int | None:
    """None: no limit. A value that is not a number is read as 0 places (see `problems`)."""
    raw = os.environ.get("AGORA_MEMBER_LIMIT", "").strip()
    if not raw:
        return None
    try:
        n = int(raw)
    except ValueError:
        return 0
    return None if n == 0 else max(0, n)


def problems() -> list[str]:
    out = []
    raw = os.environ.get("AGORA_ADMISSION_MODE", "").strip().lower()
    if raw and raw not in MODES:
        out.append("AGORA_ADMISSION_MODE must be invite, open or paused; it is read as invite")
    limit = os.environ.get("AGORA_MEMBER_LIMIT", "").strip()
    try:
        bad = bool(limit) and int(limit) < 0
    except ValueError:
        bad = True
    if bad:
        out.append("AGORA_MEMBER_LIMIT must be a whole number (0 or empty: no limit); nobody new is admitted until it is fixed")
    return out


def _has_place() -> Any:
    """SQL: this account counts as a member (passed the check, or was admitted before)."""
    return or_(User.age_checked.is_(True), User.adult_confirmed.is_(True),
               exists().where(AccountAdmission.user_id == User.id))


def member_count(db: Session) -> int:
    """People with a place: not AI agents, not deleted accounts. Banned, deactivated and paused members keep theirs."""
    return int(db.scalar(select(func.count()).select_from(User).where(
        User.is_agent.is_(False), User.status != "deleted", _has_place())) or 0)


def switch_paused(db: Session) -> bool:
    try:
        from agora.modules.tripwire.api import switch_on
    except ImportError:
        return False
    return switch_on(db, SWITCH)


def state(db: Session) -> str:
    """What someone new meets now: open | invite_only | paused | full."""
    mode = configured_mode()
    if mode == PAUSED or switch_paused(db):
        return "paused"
    limit = member_limit()
    if limit is not None and member_count(db) >= limit:
        return "full"
    return "open" if mode == OPEN else "invite_only"


def staff_state(db: Session) -> dict[str, Any]:
    limit, members, paused = member_limit(), member_count(db), switch_paused(db)
    return {"mode": configured_mode(), "state": state(db), "paused_by_switch": paused, "switch": SWITCH,
            "member_limit": limit, "members": members,
            "places_left": None if limit is None else max(0, limit - members), "problems": problems()}


def is_admitted(db: Session, user: User) -> bool:
    if user.age_checked or user.adult_confirmed:
        return True
    return bool(db.scalar(select(exists().where(AccountAdmission.user_id == user.id)))
                or db.scalar(select(exists().where(AccountAgeHold.user_id == user.id))))


def remember(db: Session, user: User, via: str = "existing") -> None:
    """Make sure an admitted account has its row (before a staff reset clears the flags that show it)."""
    if not user.is_agent and db.scalar(select(AccountAdmission.id).where(AccountAdmission.user_id == user.id)) is None:
        db.add(AccountAdmission(user_id=user.id, via=via))
        db.flush()


def joined(db: Session, user_id: str) -> dict[str, Any] | None:
    """For the member's own export: how and when they were let in."""
    row = db.scalar(select(AccountAdmission).where(AccountAdmission.user_id == user_id))
    return {"via": row.via, "recorded_at": row.created_at} if row is not None else None


def joined_times(db: Session) -> dict[str, datetime]:
    """{member id: when they were let in}. An account admitted before this record began counts from its creation.
    Deleted accounts, AI agents and staff are left out."""
    has_place = or_(User.age_checked.is_(True), User.adult_confirmed.is_(True), AccountAdmission.id.is_not(None))
    rows = db.execute(select(User.id, User.created_at, AccountAdmission.via, AccountAdmission.created_at)
                      .outerjoin(AccountAdmission, AccountAdmission.user_id == User.id)
                      .where(User.is_agent.is_(False), User.is_admin.is_(False), User.status != "deleted", has_place))
    return {uid: admitted if via in ("invite", "open") else created for uid, created, via, admitted in rows if via != "staff"}


def forget(db: Session, user_id: str) -> None:
    """The account is deleted: signing up again later needs a place again."""
    db.execute(delete(AccountAdmission).where(AccountAdmission.user_id == user_id))
    db.flush()


def _waitlist() -> Any:
    from agora.modules.waitlist import api

    return api


def check(db: Session, user: User, entry: Entry, now: datetime) -> None:
    """Raise NotAdmitted when `user` could not be admitted now. Changes nothing, so a person refused later in the
    same call (their date of birth) keeps their invite."""
    if entry.staff or user.is_admin or is_admitted(db, user):
        return
    s = state(db)
    if s in ("paused", "full"):
        raise NotAdmitted(s)
    if s == "invite_only":
        if not (entry.invite_code or "").strip():
            raise NotAdmitted("invite_required")
        if not _waitlist().invite_usable(db, entry.invite_code, now):
            raise NotAdmitted("invite_invalid")


def admit(db: Session, user: User, entry: Entry, now: datetime) -> None:
    """Give `user` a place, using up the invite. Raises NotAdmitted, with nothing written, when someone else took the
    last place or used the code first. The caller holds the lock on the user's row."""
    if is_admitted(db, user):
        remember(db, user)
        return
    if entry.staff or user.is_admin:
        remember(db, user, "staff")
        return
    if member_limit() is not None and db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('account.admission'))"))
    s = state(db)  # counted after the lock: everyone admitted before us is committed and visible
    if s in ("paused", "full"):
        raise NotAdmitted(s)
    if s == "invite_only":
        if not _waitlist().use_invite(db, entry.invite_code, user.id, now):
            raise NotAdmitted("invite_invalid")
        remember(db, user, "invite")
        return
    remember(db, user, "open")
