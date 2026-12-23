"""Job: send the queued invites (every minute; api.PERIODIC_JOBS). Same promise as the confirmation e-mail (jobs.py):
one request by staff is one message, never two.

  queued --claim (committed)--> claimed --hand-off (compare-and-set, committed)--> handed_off --DATA--> sent

The code is made at the claim and only its hash is kept. The hand-off succeeds only while the invite is still this
worker's claim, is not revoked, and its waitlist row still exists and is confirmed: someone who unsubscribed after
staff pressed the button is not written to.

- Relay failure before the hand-off: back to queued, and the shared back-off of the waitlist e-mail applies.
- This one address turned away for now: back to queued, tried again later by itself (retry.py); the others go on.
- Permanently refused (5xx): `refused`, the code is dropped, staff see it.
- Failure while or after the content went out: `unsure`. The code stays valid (the person may have it); it is never
  sent again by itself, staff may send it again on purpose (which makes a new code).
- A worker that stopped: a stale claim is queued again, a stale hand-off becomes `unsure`.

Nothing is sent while the sender identity or the relay is not set up (config.problems, production), or while Agora takes
nobody (paused or full): an invite must open a door. Invites come out of the same sending budget as the confirmations and
stop with them: staff hold, too many refused addresses today, hour or day used up (sending.py).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, exists, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.jobs import commit_point

from . import invite_wording, mailer, retry, sending, wording
from .config import WaitlistSettings, problems, sender_contact, waitlist_settings, web_url
from .invites import code_hash, invite_url, lifetime, new_code
from .jobs import BATCH, _back_off, _counter, _note_failure, _set_counter, next_attempt_at
from .models import WaitlistEntry, WaitlistInvite
from .service import _lang, one_click_url, unsubscribe_page_url

log = logging.getLogger("agora.waitlist")
NO_CODE = {"code_hash": None, "sent_at": None, "expires_at": None}


def _set(db: Session, invite_id: str, was: str, h: str | None, **values: object) -> bool:
    """Compare-and-set on this worker's own claim."""
    n = db.execute(update(WaitlistInvite).where(
        WaitlistInvite.id == invite_id, WaitlistInvite.delivery == was, WaitlistInvite.code_hash == h)
        .values(**values).execution_options(synchronize_session=False)).rowcount  # type: ignore[attr-defined]
    db.flush()
    return bool(n)


def _on_list():
    return exists().where(WaitlistEntry.id == WaitlistInvite.entry_id, WaitlistEntry.status == "confirmed")


def recover(db: Session, now: datetime) -> dict[str, int]:
    """Claims of a worker that stopped, and queued invites whose person left the waitlist (deleted, never sent)."""
    cutoff = now - timedelta(minutes=max(5, waitlist_settings().claim_stale_minutes))

    def stale(state: str, **values: object) -> int:
        return db.execute(update(WaitlistInvite).where(  # type: ignore[attr-defined]
            WaitlistInvite.delivery == state, WaitlistInvite.sent_at < cutoff).values(**values)
            .execution_options(synchronize_session=False)).rowcount or 0

    out = {"requeued": stale("claimed", delivery="queued", **NO_CODE), "unsure": stale("handed_off", delivery="unsure")}
    out["left"] = db.execute(delete(WaitlistInvite).where(WaitlistInvite.delivery == "queued", ~_on_list())  # type: ignore[attr-defined]
                             .execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    return out


def held_because(db: Session, s: WaitlistSettings | None = None, now: datetime | None = None) -> str | None:
    """Why queued invites are not going out now: "email" (settings), "paused", "full", a reason of
    `sending.blocked_until` ("held_by_staff", "refusals", "daily_budget", "hourly_budget") or None."""
    s = s or waitlist_settings()
    if problems(s):
        return "email"
    try:
        from agora.modules.account.api import admission_state
    except ImportError:
        return "paused"  # nobody could be admitted
    state = admission_state(db)
    if state in ("paused", "full"):
        return state
    block = sending.blocked_until(db, now or utcnow(), s)
    return block[0] if block else None


def send_invites(db: Session, now: datetime | None = None) -> dict[str, int | str]:
    now, s = now or utcnow(), waitlist_settings()
    stats: dict[str, int | str] = {"sent": 0, "deferred": 0, "waiting": 0, "refused": 0, "skipped": 0, **recover(db, now)}
    stats.setdefault("unsure", 0)
    commit_point(db)
    ids = list(db.scalars(select(WaitlistInvite.id).join(WaitlistEntry, WaitlistEntry.id == WaitlistInvite.entry_id).where(
        WaitlistInvite.delivery == "queued", WaitlistInvite.revoked_at.is_(None), WaitlistInvite.used_at.is_(None),
        retry.due(WaitlistInvite, now)).order_by(WaitlistInvite.created_at, WaitlistEntry.confirmed_at, WaitlistInvite.id).limit(BATCH)))
    if not ids:
        return stats
    held = held_because(db, s, now)
    if held:
        log.warning("waitlist: %d or more invites held (%s)", len(ids), held)
        return {**stats, "held": held}
    retry_at = next_attempt_at(db)
    if retry_at is not None and now < retry_at:
        return {**stats, "backing_off": 1}
    sender = mailer.get_sender()
    in_a_row = 0
    for invite_id in ids:
        block = sending.blocked_until(db, now, s)  # read again each time: staff or another worker may have stopped it
        if block:
            return {**stats, "held": block[0]}
        outcome = _send_one(db, sender, invite_id, now, s)
        stats[outcome] = int(stats[outcome]) + 1
        commit_point(db)
        in_a_row = in_a_row + 1 if outcome == "waiting" else 0
        if in_a_row >= retry.RELAY_AFTER:
            _back_off(db, now)
            break
        if outcome == "deferred":
            break
    return stats


def _mail(entry: WaitlistEntry, code: str, expires: datetime, s: WaitlistSettings) -> mailer.Mail:
    lang = _lang(entry.lang)
    text = invite_wording.BODY[lang].format(
        until=invite_wording.day(expires, lang), invite_url=invite_url(code), invite_page=f"{web_url()}/invite", code=code,
        unsubscribe_url=unsubscribe_page_url(entry.id),
        consent=wording.consent_text(entry.consent_version, lang, entry.consent_sender),
        sender_name=s.sender_name.strip() or wording.UNSET_SENDER[lang], sender_address=s.sender_address.strip() or "-",
        contact=sender_contact(s))
    headers = {"List-Unsubscribe": f"<{one_click_url(entry.id)}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    return mailer.Mail(entry.email, invite_wording.SUBJECT[lang], text, headers)


def _send_one(db: Session, sender: mailer.Sender, invite_id: str, now: datetime, s: WaitlistSettings) -> str:
    if not sending.reserve(db, now, s):
        return "skipped"  # another worker took the last unit
    code = new_code()
    h, expires = code_hash(code), now + lifetime()
    claimed = db.execute(update(WaitlistInvite).where(
        WaitlistInvite.id == invite_id, WaitlistInvite.delivery == "queued", WaitlistInvite.revoked_at.is_(None))
        .values(delivery="claimed", code_hash=h, sent_at=now, expires_at=expires)
        .execution_options(synchronize_session=False)).rowcount  # type: ignore[attr-defined]
    if not claimed:
        sending.refund(db, now)
        return "skipped"
    commit_point(db)  # durable claim before any contact with the relay
    inv = db.get(WaitlistInvite, invite_id)
    entry = db.get(WaitlistEntry, inv.entry_id, populate_existing=True) if inv is not None and inv.entry_id else None
    if inv is None or entry is None:
        sending.refund(db, now)
        _set(db, invite_id, "claimed", h, delivery="queued", **NO_CODE)  # `recover` deletes it on the next run
        return "skipped"
    handed: bool | None = None

    def hand_off() -> bool:
        nonlocal handed
        n = db.execute(update(WaitlistInvite).where(
            WaitlistInvite.id == invite_id, WaitlistInvite.delivery == "claimed", WaitlistInvite.code_hash == h,
            WaitlistInvite.revoked_at.is_(None), _on_list()).values(delivery="handed_off")
            .execution_options(synchronize_session=False)).rowcount  # type: ignore[attr-defined]
        commit_point(db)  # committed before DATA: from here on this claim is never queued again by itself
        handed = bool(n)
        return handed

    try:
        sender.send(_mail(entry, code, expires, s), hand_off)
    except mailer.Refused as exc:
        log.warning("waitlist invite refused by the relay (%s)", exc)
        for was in ("claimed", "handed_off"):
            _set(db, invite_id, was, h, delivery="refused", **NO_CODE)
        _note_failure(db, "invite_refused", now)
        sending.note_refusal(db, now)
        return "refused"
    except Exception as exc:  # noqa: BLE001 - classified below; never the address in the log
        why = exc if isinstance(exc, mailer.SendError) else type(exc).__name__
        if isinstance(exc, mailer.NotSent) or not handed:
            sending.refund(db, now)
        if handed is False:  # revoked, or left the waitlist, in the meantime: not a relay problem
            _set(db, invite_id, "claimed", h, delivery="queued", **NO_CODE)
            return "skipped"
        if isinstance(exc, mailer.NotSent) or not handed:
            log.warning("waitlist invite not sent (%s); will try again later", why)
            one = isinstance(exc, mailer.NotSentToRecipient)
            again = retry.after(inv.tries, now) if one else {}
            for was in ("claimed", "handed_off"):
                _set(db, invite_id, was, h, delivery="queued" if again is not None else "refused", **NO_CODE, **(again or {}))
            _note_failure(db, "invite_deferred" if again is not None else "invite_refused", now)
            if one:
                return "waiting" if again is not None else "refused"
            _back_off(db, now)
            return "deferred"
        log.warning("waitlist invite may have been sent (%s); never sent again by itself", why)
        _set(db, invite_id, "handed_off", h, delivery="unsure")
        _note_failure(db, "invite_unsure", now)
        return "unsure"
    _set(db, invite_id, "handed_off", h, delivery="sent")
    backoff = _counter(db, "send_backoff")
    if backoff is not None and backoff.value:
        _set_counter(db, "send_backoff", 0, now)
    return "sent"
