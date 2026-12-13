"""The one-time sign-up age check (audit C1). Callers own the transaction (flush only).

Rules: adults-only (18+) for now (the founder 2026-12-12), reversible with AGORA_MIN_AGE (13 or 18, default 18; anything
else means 18). At 13 (the 2026-12-06 rule) paid, payment, escrow, deal, contract and payout features still need 18+.
- The birth date is used once to work out `age_checked` (minimum age or older) and `adult_confirmed` (18+), then
  dropped: never stored, never logged, never echoed. With the minimum at 18, everyone who passes is both.
- Write-once: after the check, a second call with the same outcome answers the same result; a different outcome is
  refused (409). Only staff can reset the check (`staff_reset`, audited by the router), and a reset never grants
  anything: the member enters their date again.
- `adult_confirmed` comes ONLY from the birth-date check. The old `/confirm-adult` route reports the derived status
  and never upgrades anyone.
- "Today" is the UTC date. A refusal one day before the birthday that makes the person old enough gets the same
  neutral answer but no cooldown marker (it may already be that birthday in their time zone; they retry tomorrow).
- A refusal (under the minimum age) stores a keyed hash of the sign-in subject, and one of the verified e-mail (review safety #10:
  deleting the account and signing up again gets a new subject), with an expiry (AGORA_AGE_REFUSAL_COOLDOWN_HOURS,
  default 168), so the check cannot be retried right away with another date. No date, age, email or user id is kept;
  the row is deleted when it expires (`purge_refusals`, a worker job) or when staff reset the check.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.core.models import User

from .models import AccountAgeRefusal

ADULT_AGE = 18
LOWEST_MIN_AGE = 13  # the law's floor without parental consent; the 2026-12-06 rule (open from 13)
REFUSED_DETAIL = "We can't create an Agora account for you right now."
ALREADY_DONE_DETAIL = "The age check is already done for this account. If it is wrong, contact support."


class AgeCheckError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status, self.detail = status, detail


def min_age() -> int:
    """The minimum age to join: AGORA_MIN_AGE, 13 or 18, default 18 (adults-only, the founder 2026-12-12). Anything
    else (unset, not a number, any other number) means 18, so a typo can only make Agora stricter. Only these two values:
    a check passed under 18 records no age band, so a minimum in between could not be held for existing accounts."""
    raw = os.environ.get("AGORA_MIN_AGE", str(ADULT_AGE)).strip()
    return LOWEST_MIN_AGE if raw == str(LOWEST_MIN_AGE) else ADULT_AGE


def younger_members_open() -> bool:
    """Does Agora currently admit members under 18 (AGORA_MIN_AGE below 18)?"""
    return min_age() < ADULT_AGE


def cooldown() -> timedelta:
    try:
        hours = int(os.environ.get("AGORA_AGE_REFUSAL_COOLDOWN_HOURS", "168"))
    except ValueError:
        hours = 168
    return timedelta(hours=max(1, hours))


def age_on(birth: date, today: date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def _subject_hash(user: User) -> str:
    """Keyed hash of the sign-in subject (Keycloak `sub`; the user id for dev sign-in). Not reversible without the
    server key, and different from every other hash Agora keeps (own domain prefix)."""
    s = get_settings()
    key = hashlib.sha256(("agora-account-age-refusal:" + (s.secrets_key or s.internal_webhook_secret)).encode()).digest()
    return hmac.new(key, (user.keycloak_sub or "user:" + user.id).encode(), hashlib.sha256).hexdigest()


def _email_hash(user: User) -> str | None:
    """Keyed hash of the verified sign-in e-mail (review safety #10), normalized (lower case, "+tag" dropped), so
    deleting the account and signing up again with the same e-mail (a new subject) meets the same cooldown. Own
    domain prefix: never equal to any other hash Agora keeps; the e-mail itself is never stored here."""
    email = (user.email or "").strip().lower()
    if "@" not in email:
        return None
    local, _, domain = email.rpartition("@")
    local = local.split("+", 1)[0]
    if not local or not domain:
        return None
    s = get_settings()
    key = hashlib.sha256(("agora-account-age-refusal-email:" + (s.secrets_key or s.internal_webhook_secret)).encode()).digest()
    return hmac.new(key, f"{local}@{domain}".encode(), hashlib.sha256).hexdigest()


def _marker_hashes(user: User) -> list[str]:
    return [h for h in (_subject_hash(user), _email_hash(user)) if h]


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _refusal(db: Session, user: User, now: datetime) -> AccountAgeRefusal | None:
    live = None
    for row in db.scalars(select(AccountAgeRefusal).where(AccountAgeRefusal.subject_hash.in_(_marker_hashes(user)))):
        if _aware(row.expires_at) <= now:
            db.delete(row)
        else:
            live = live or row
    db.flush()
    return live


def write_markers(db: Session, user: User, now: datetime | None = None) -> None:
    """Write (or extend) the keyed subject and e-mail refusal markers for `user`, expiring after the cooldown. Safe
    when another worker writes the same marker at the same time (the later expiry wins)."""
    expires = (now or utcnow()) + cooldown()
    for h in _marker_hashes(user):
        row = db.scalar(select(AccountAgeRefusal).where(AccountAgeRefusal.subject_hash == h))
        if row is None:
            try:
                with db.begin_nested():
                    db.add(AccountAgeRefusal(subject_hash=h, expires_at=expires))
                    db.flush()
                continue
            except IntegrityError:
                row = db.scalar(select(AccountAgeRefusal).where(AccountAgeRefusal.subject_hash == h))
        if row is not None and _aware(row.expires_at) < expires:
            row.expires_at = expires
    db.flush()


def clear_markers(db: Session, user: User) -> None:
    db.execute(delete(AccountAgeRefusal).where(AccountAgeRefusal.subject_hash.in_(_marker_hashes(user))))
    db.flush()


def is_checked(user: User) -> bool:
    return bool(user.age_checked)


def status(user: User) -> dict[str, bool]:
    return {"age_checked": bool(user.age_checked or user.adult_confirmed), "adult_confirmed": bool(user.adult_confirmed)}


def _activate(db: Session, user: User) -> None:
    if user.status == "pending":
        user.status = "active"
    db.flush()
    events.publish(db, "user.age_checked", {"user_id": user.id, "adult": user.adult_confirmed})


def confirm_age(db: Session, user: User, birth_date: date, now: datetime | None = None) -> dict[str, bool]:
    now = now or utcnow()
    today = now.astimezone(UTC).date()
    from . import agehold

    if agehold.is_held(db, user.id):  # an earlier 13-17 check while Agora is 18+: paused, not re-checkable
        raise AgeCheckError(403, agehold.HELD_DETAIL)
    if birth_date > today or birth_date.year < today.year - 120:
        raise AgeCheckError(400, "enter a real date of birth")
    age = age_on(birth_date, today)
    adult, minimum = age >= ADULT_AGE, min_age()
    if user.age_checked:  # write-once: the same answer again is fine, a different one is not
        if age >= minimum and adult == bool(user.adult_confirmed):
            return status(user)
        raise AgeCheckError(409, ALREADY_DONE_DETAIL)
    if _refusal(db, user, now) is not None:
        raise AgeCheckError(403, REFUSED_DETAIL)  # same neutral answer as the refusal itself
    if age < minimum:
        if age_on(birth_date, today + timedelta(days=1)) >= minimum:
            # Of age tomorrow (UTC), so possibly already today in the member's own time zone: the same neutral answer,
            # but no cooldown, so they can try again the next day. Nobody is admitted before the UTC date allows it.
            raise AgeCheckError(403, REFUSED_DETAIL)
        write_markers(db, user, now)
        if user.zulip_user_id or user.mastodon_account_id:  # made by an older flow: switch it off (audit N5)
            from . import remote

            remote.sync(db, user)
        raise AgeCheckError(403, REFUSED_DETAIL)
    # The first real check decides both flags; an older self-declared "adult" flag is replaced by the derived one.
    # Conditional update: of two concurrent first checks exactly one writes (write-once also under races).
    res = db.execute(update(User).where(User.id == user.id, User.age_checked.is_(False))
                     .values(age_checked=True, adult_confirmed=adult).execution_options(synchronize_session=False))
    db.refresh(user)
    if res.rowcount != 1:  # type: ignore[attr-defined]
        if adult == bool(user.adult_confirmed):
            return status(user)
        raise AgeCheckError(409, ALREADY_DONE_DETAIL)
    _activate(db, user)
    return status(user)


def confirm_adult_legacy(user: User) -> dict[str, bool]:
    """`POST /confirm-adult` (older clients): report the derived status, never upgrade on a bare claim."""
    if not (user.age_checked or user.adult_confirmed):
        raise AgeCheckError(409, "finish the age check first (POST /v1/account/confirm-age)")
    return status(user)


def staff_reset(db: Session, user: User) -> dict[str, Any]:
    """Staff correction for a genuine typo: clear both flags and any refusal marker, so the member enters their date
    once more. Grants nothing by itself (an age hold is cleared too: the new date decides, under today's minimum age).
    The router requires a moderator and records it in the staff audit log."""
    from . import agehold

    before = status(user)
    agehold.forget(db, user.id)
    user.age_checked, user.adult_confirmed = False, False
    clear_markers(db, user)
    events.publish(db, "account.age_check_reset", {"user_id": user.id})
    return {"user_id": user.id, "before": before, **status(user)}


def purge_refusals(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: delete expired refusal markers."""
    res = db.execute(delete(AccountAgeRefusal).where(AccountAgeRefusal.expires_at <= (now or utcnow())))
    db.flush()
    return {"purged": int(res.rowcount or 0)}  # type: ignore[attr-defined]
