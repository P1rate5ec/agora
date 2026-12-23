"""Age holds: members who passed the age check as 13-17 while Agora was open from 13 (the 2026-12-06 rule), now that
the minimum age is 18 (the founder 2026-12-12, AGORA_MIN_AGE). Callers own the transaction (flush only).

Hold (minimum 18): the account goes back to the "age check not passed" state, so the one front door (core auth)
lets it reach only the routes for an unchecked account: see the account, download or delete its data, deactivate.
- `age_checked` is cleared and an `AccountAgeHold` row records the hold and the status before it. The row is the
  proof of the earlier 13-17 outcome; no date or age is stored anywhere.
- status "active" becomes "pending" (out of every directory, search, matching and group list, like a new account
  that has not finished the check). Banned, deactivated and pending accounts keep their status.
- The sign-in role for the chat and feed engines is revoked and both engine accounts are switched off (the same
  handlers as a staff age-check reset); owned AI agents stop with their owner (core auth).
- The same keyed subject marker as a refusal at the check is written (agegate.write_markers, normal cooldown, origin
  "hold"), and again when a held account is deleted (origin "held_deletion"; with the e-mail marker too when the
  member's own sign-in token showed a verified e-mail, `note_email_verified`), so a new sign-up after deleting it
  meets the cooldown. When the minimum goes back to 13 these markers are cleared; genuine refusals are not.
  Two workers holding the same account at once is harmless (the unique hold row decides; the second one stops).
- A held account cannot redo the check (agegate answers HELD_DETAIL): only staff can reset it (`agegate.staff_reset`
  clears the hold), so a member who has turned 18 since can ask support.
Release (minimum back to 13): flags and status are restored, the row and the markers are deleted, and
`user.age_checked` is published again, which re-grants the role, re-applies the younger members' feed settings and switches the engine
accounts back on. Nothing is ever deleted by a hold.

Runs as the worker job `account.apply_age_holds` (api.PERIODIC_JOBS). Before it reaches an account, core auth
(`age_passed`) already refuses a 13-17 check while the minimum is 18, and the account is still a younger member
(account.api.is_younger_member), shown to and reachable by no one else.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.models import User

from .models import AccountAgeHold

log = logging.getLogger("agora.account.agehold")
HELD_DETAIL = ("Your Agora account is paused for now. Your data is kept: you can still download it or delete your "
               "account. If you think this is a mistake, contact support.")
BATCH = 500


def is_held(db: Session, user_id: str) -> bool:
    return db.scalar(select(AccountAgeHold.id).where(AccountAgeHold.user_id == user_id)) is not None


def forget(db: Session, user_id: str) -> None:
    """Drop the hold row (account deleted, or staff reset the age check)."""
    db.execute(delete(AccountAgeHold).where(AccountAgeHold.user_id == user_id))
    db.flush()


def hold(db: Session, user: User) -> bool:
    """Pause one 13-17 account. True if it was held now."""
    if user.is_agent or user.status == "deleted" or not user.age_checked or user.adult_confirmed:
        return False
    if is_held(db, user.id):
        return False
    try:  # two workers running the job at once: the second one's insert meets the unique index and stops here
        with db.begin_nested():
            db.add(AccountAgeHold(user_id=user.id, prior_status=user.status))
            db.flush()
    except IntegrityError:
        return False
    from .agegate import ORIGIN_HOLD, write_markers

    # The subject marker (the e-mail one only when its verification is known: never from this job). Origin "hold":
    # cleared again when the minimum goes back to 13.
    write_markers(db, user, origin=ORIGIN_HOLD)
    user.age_checked = False
    if user.status == "active":
        user.status = "pending"
    db.flush()
    events.publish(db, "account.age_hold", {"user_id": user.id, "held": True})
    return True


def note_email_verified(db: Session, user_id: str, verified: bool) -> None:
    """A held member's own request showed whether their sign-in e-mail is verified (agegate.token_email_verified).
    Deleting the account then writes the e-mail cooldown marker only if it was."""
    row = db.scalar(select(AccountAgeHold).where(AccountAgeHold.user_id == user_id))
    if row is not None and bool(row.email_verified) != verified:
        row.email_verified = verified
        db.flush()


def park_reactivated(db: Session, user: User) -> None:
    """A held account that was deactivated and is now reactivated stays paused: the status it would have had is
    remembered on the hold (restored on release) and it gets "pending" meanwhile."""
    row = db.scalar(select(AccountAgeHold).where(AccountAgeHold.user_id == user.id))
    if row is not None and user.status == "active":
        row.prior_status, user.status = "active", "pending"
        db.flush()


def release(db: Session, row: AccountAgeHold) -> bool:
    """Restore one held account. True if it was released now."""
    user = db.get(User, row.user_id)
    db.delete(row)
    if user is None or user.status == "deleted" or user.age_checked or user.adult_confirmed:
        db.flush()  # gone, or checked again since (staff reset and a new check): nothing to restore
        return False
    from .agegate import HOLD_ORIGINS, clear_markers

    clear_markers(db, user, HOLD_ORIGINS)  # a genuine refusal marker for the same hash stays
    user.age_checked = True
    if user.status == "pending" and row.prior_status in ("active", "pending"):
        user.status = row.prior_status
    db.flush()
    events.publish(db, "account.age_hold", {"user_id": user.id, "held": False})
    events.publish(db, "user.age_checked", {"user_id": user.id, "adult": False})  # role, feed settings, engines
    return True


def apply(db: Session) -> dict[str, Any]:
    """Job: with the minimum at 18, hold every 13-17 account; at 13, release every hold."""
    from .agegate import clear_hold_markers, min_age, younger_members_open

    held = released = 0
    if younger_members_open():
        for row in db.scalars(select(AccountAgeHold).limit(BATCH)).all():
            released += int(release(db, row))
        clear_hold_markers(db)  # also those of held accounts deleted since (no hold row left to release)
    else:
        users = db.scalars(select(User).where(User.is_agent.is_(False), User.age_checked.is_(True),
                                              User.adult_confirmed.is_(False), User.status != "deleted")
                           .limit(BATCH)).all()
        for u in users:
            held += int(hold(db, u))
    if held or released:
        log.info("age holds: held %d, released %d (minimum age %d)", held, released, min_age())
    return {"min_age": min_age(), "held": held, "released": released}
