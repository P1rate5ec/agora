"""Invites: a single-use, expiring, revocable code that lets one person become a member (README "Invites").

- The code is 20 characters of an alphabet without look-alikes (100 random bits), shown as AGORA-XXXXX-XXXXX-XXXXX-XXXXX
  so it can also be typed on a phone. Only its SHA-256 is stored. A code sent by e-mail is made at the moment of
  sending (invite_jobs.py) and exists nowhere else.
- E-mail goes only to confirmed waitlist addresses: their consent covers "to invite you to join", every message
  carries their working unsubscribe link, and unsubscribing deletes the row, so nobody who unsubscribed can be written
  to. For anyone else staff make a link and hand it over themselves; Agora sends nothing and stores no address.
- NOT bound to the invited address, on purpose: people sign in with ORCID, Apple's private relay or their
  institution's address, which often differs from the one they joined the waitlist with. A bound code would refuse
  them, and saying why would tell a stranger that the code is real. A forwarded code still admits one person only.
- One row per waitlist address (unique), so two admins pressing the button together invite nobody twice.
- Using a code is one conditional UPDATE: of two people with the same code exactly one gets in. Every code that does
  not work gets the same answer.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from agora.core.ids import new_id, utcnow
from agora.core.models import User

from .addresses import InvalidEmail, normalise_email
from .config import waitlist_settings, web_url
from .models import WaitlistEntry, WaitlistInvite
from .service import aware

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base 32: no I, L, O, U
LENGTH = 20
MAX_BATCH = 500
RESEND_WAIT = timedelta(minutes=10)
WAITING = ("queued", "claimed", "handed_off")
_LOOKALIKE = str.maketrans({"I": "1", "L": "1", "O": "0"})


def new_code() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
    return "AGORA-" + "-".join(raw[i:i + 5] for i in range(0, LENGTH, 5))


def normalise_code(text: str | None) -> str | None:
    """The 20 characters of a code as typed or pasted (spaces, dashes, lower case, a whole invite link), else None."""
    t = (text or "").strip()
    if "code=" in t:
        t = t.rsplit("code=", 1)[1].split("&", 1)[0]
    t = re.sub(r"[\s\-\u2010-\u2015]", "", t).upper()
    if len(t) == LENGTH + 5 and t.startswith("AGORA"):
        t = t[5:]
    t = t.translate(_LOOKALIKE)
    return t if len(t) == LENGTH and all(c in ALPHABET for c in t) else None


def code_hash(text: str | None) -> str | None:
    code = normalise_code(text)
    return hashlib.sha256(code.encode()).hexdigest() if code else None


def invite_url(code: str) -> str:
    return f"{web_url()}/invite#code={code}"


def lifetime() -> timedelta:
    return timedelta(days=max(1, waitlist_settings().invite_days))


# ---- using a code --------------------------------------------------------------------------------------------------

def _live(h: str, now: datetime) -> tuple[Any, ...]:
    return (WaitlistInvite.code_hash == h, WaitlistInvite.used_at.is_(None), WaitlistInvite.revoked_at.is_(None),
            WaitlistInvite.expires_at > now)


def usable(db: Session, code: str | None, now: datetime | None = None) -> bool:
    h = code_hash(code)
    return h is not None and db.scalar(select(WaitlistInvite.id).where(*_live(h, now or utcnow()))) is not None


def use(db: Session, code: str | None, user_id: str, now: datetime | None = None) -> bool:
    """Use the code up for `user_id`. True for exactly one caller, whoever else presents it at the same moment."""
    h, now = code_hash(code), now or utcnow()
    if h is None:
        return False
    n = db.execute(update(WaitlistInvite).where(*_live(h, now)).values(used_at=now, used_by=user_id)
                   .execution_options(synchronize_session=False)).rowcount  # type: ignore[attr-defined]
    db.flush()
    return n == 1


# ---- staff: who can be invited --------------------------------------------------------------------------------------

def _is_member() -> Any:
    """SQL: someone with this waitlist address is already a member."""
    return exists().where(func.lower(User.email) == WaitlistEntry.email, User.status != "deleted",
                          or_(User.age_checked.is_(True), User.adult_confirmed.is_(True)))


def _eligible(field: str | None) -> list[Any]:
    """Confirmed, never invited (also not revoked or expired: those are a decision of their own), not a member yet."""
    out = [WaitlistEntry.status == "confirmed", ~exists().where(WaitlistInvite.entry_id == WaitlistEntry.id), ~_is_member()]
    return out + ([WaitlistEntry.field == field] if field else [])


def eligible_by_field(db: Session) -> dict[str, int]:
    rows = db.execute(select(WaitlistEntry.field, func.count()).where(*_eligible(None)).group_by(WaitlistEntry.field))
    return {f: int(n) for f, n in rows}


def open_count(db: Session, now: datetime | None = None) -> int:
    """Invites that may still turn into members: on their way, or out and not used, revoked or expired."""
    now = now or utcnow()
    return int(db.scalar(select(func.count()).select_from(WaitlistInvite).where(
        WaitlistInvite.used_at.is_(None), WaitlistInvite.revoked_at.is_(None), WaitlistInvite.delivery != "refused",
        or_(WaitlistInvite.expires_at.is_(None), WaitlistInvite.expires_at > now))) or 0)


def preview(db: Session, field: str | None, count: int) -> dict[str, Any]:
    eligible = int(db.scalar(select(func.count()).select_from(WaitlistEntry).where(*_eligible(field))) or 0)
    return {"eligible": eligible, "will_invite": min(eligible, max(0, count)), "open_invites": open_count(db)}


def _queue(db: Session, entries: list[tuple[str, str]], staff_id: str, now: datetime) -> int:
    if not entries:
        return 0
    ins = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = ins(WaitlistInvite).values([
        {"id": new_id(), "entry_id": eid, "lang": lang, "delivery": "queued", "invited_by": staff_id, "created_at": now,
         "updated_at": now} for eid, lang in entries]).on_conflict_do_nothing(index_elements=["entry_id"])
    n = len(db.execute(stmt.returning(WaitlistInvite.id)).all())
    db.flush()
    return n


def invite_batch(db: Session, field: str | None, count: int, staff_id: str) -> int:
    """Queue invites for the `count` people who confirmed first (in `field`, when given). Returns how many."""
    rows = db.execute(select(WaitlistEntry.id, WaitlistEntry.lang).where(*_eligible(field))
                      .order_by(WaitlistEntry.confirmed_at, WaitlistEntry.id).limit(min(max(0, count), MAX_BATCH)))
    return _queue(db, [(r.id, r.lang) for r in rows], staff_id, utcnow())


NOT_ON_LIST = ("This is not a confirmed waitlist address, so Agora may not e-mail it. Make an invite link instead and "
               "hand it over yourself.")


def invite_address(db: Session, email: str, staff_id: str) -> dict[str, Any]:
    """Queue an invite for one confirmed waitlist address. {"result": queued | already | member, "invite"}."""
    try:
        address = normalise_email(email)
    except InvalidEmail as exc:
        raise HTTPException(422, f"Email: {exc}") from None
    entry = db.scalar(select(WaitlistEntry).where(WaitlistEntry.email == address, WaitlistEntry.status == "confirmed"))
    if entry is None:
        raise HTTPException(404, NOT_ON_LIST)
    inv = db.scalar(select(WaitlistInvite).where(WaitlistInvite.entry_id == entry.id))
    if inv is not None:
        return {"result": "already", "invite": describe(inv, entry.email)}
    if db.scalar(select(WaitlistEntry.id).where(WaitlistEntry.id == entry.id, _is_member())) is not None:
        return {"result": "member", "invite": None}
    queued = _queue(db, [(entry.id, entry.lang)], staff_id, utcnow())
    inv = db.scalar(select(WaitlistInvite).where(WaitlistInvite.entry_id == entry.id))
    return {"result": "queued" if queued else "already", "invite": describe(inv, entry.email) if inv else None}


def make_link(db: Session, staff_id: str, now: datetime | None = None) -> dict[str, Any]:
    """A code staff hand over themselves. The only time a code is ever shown to staff; it cannot be shown again."""
    now, code = now or utcnow(), new_code()
    inv = WaitlistInvite(delivery="link", code_hash=code_hash(code), invited_by=staff_id, expires_at=now + lifetime())
    db.add(inv)
    db.flush()
    return {"code": code, "url": invite_url(code), "invite": describe(inv, None, now)}


# ---- staff: one invite -----------------------------------------------------------------------------------------------

def _get(db: Session, invite_id: str) -> tuple[WaitlistInvite, WaitlistEntry | None]:
    inv = db.get(WaitlistInvite, invite_id)
    if inv is None:
        raise HTTPException(404, "This invite does not exist.")
    return inv, db.get(WaitlistEntry, inv.entry_id) if inv.entry_id else None


def revoke(db: Session, invite_id: str, now: datetime | None = None) -> dict[str, Any]:
    inv, entry = _get(db, invite_id)
    n = db.execute(update(WaitlistInvite).where(WaitlistInvite.id == invite_id, WaitlistInvite.used_at.is_(None))
                   .values(revoked_at=func.coalesce(WaitlistInvite.revoked_at, now or utcnow()), code_hash=None)
                   .execution_options(synchronize_session=False)).rowcount  # type: ignore[attr-defined]
    if n != 1:
        raise HTTPException(409, "This invite was already used. To remove the member, use the member tools.")
    db.refresh(inv)
    return describe(inv, entry.email if entry else None)


def resend(db: Session, invite_id: str, now: datetime | None = None) -> dict[str, Any]:
    """Send again with a NEW code (the earlier link stops working at once). Also brings back an expired or revoked one."""
    now = now or utcnow()
    inv, entry = _get(db, invite_id)
    if inv.entry_id is None:
        raise HTTPException(409, "This invite was a link you handed over yourself. Make a new link instead.")
    if entry is None or entry.status != "confirmed":
        raise HTTPException(409, "This person left the waitlist, so Agora may not e-mail them any more.")
    if inv.delivery in WAITING and inv.revoked_at is None:
        raise HTTPException(409, "This invite is already waiting to be sent.")
    if inv.sent_at is not None and (aware(inv.sent_at) or now) > now - RESEND_WAIT:
        raise HTTPException(409, "This invite was sent a few minutes ago. Wait a little before sending it again.")
    n = db.execute(update(WaitlistInvite).where(
        WaitlistInvite.id == invite_id, WaitlistInvite.used_at.is_(None), WaitlistInvite.delivery.not_in(("claimed", "handed_off")))
        .values(delivery="queued", code_hash=None, revoked_at=None, expires_at=None, sent_at=None,
                tries=0, next_try_at=None)
        .execution_options(synchronize_session=False)).rowcount  # type: ignore[attr-defined]
    if n != 1:
        raise HTTPException(409, "This invite was already used, or is being sent right now.")
    db.refresh(inv)
    return describe(inv, entry.email)


# ---- staff: lists and counts -----------------------------------------------------------------------------------------

def status_of(inv: WaitlistInvite, now: datetime) -> str:
    """joined | revoked | waiting | refused | unsure | expired | invited."""
    if inv.used_at is not None:
        return "joined"
    if inv.revoked_at is not None:
        return "revoked"
    if inv.delivery in WAITING:
        return "waiting"
    if inv.delivery == "refused":
        return "refused"
    if inv.expires_at is not None and (aware(inv.expires_at) or now) <= now:
        return "expired"
    return "unsure" if inv.delivery == "unsure" else "invited"


STATUSES = ("invited", "joined", "expired", "waiting", "unsure", "refused", "revoked")


def mask(email: str) -> str:
    """Enough to recognise the person one is looking for, not enough to copy a list of addresses."""
    local, _, domain = email.partition("@")
    return f"{local[:2]}…@{domain}"


def _iso(dt: datetime | None) -> str | None:
    return (aware(dt) or dt).isoformat() if dt else None


def describe(inv: WaitlistInvite, email: str | None, now: datetime | None = None) -> dict[str, Any]:
    return {"id": inv.id, "kind": "link" if inv.entry_id is None else "email", "address": mask(email) if email else None,
            "status": status_of(inv, now or utcnow()), "created_at": _iso(inv.created_at),
            "sent_at": _iso(inv.sent_at) if inv.delivery in ("sent", "unsure") else None,
            "expires_at": _iso(inv.expires_at), "joined_at": _iso(inv.used_at)}


def _status_filter(status: str, now: datetime) -> list[Any]:
    i, open_ = WaitlistInvite, [WaitlistInvite.used_at.is_(None), WaitlistInvite.revoked_at.is_(None)]
    live = or_(i.expires_at.is_(None), i.expires_at > now)
    return {"joined": [i.used_at.is_not(None)], "revoked": [i.used_at.is_(None), i.revoked_at.is_not(None)],
            "waiting": [*open_, i.delivery.in_(WAITING)], "refused": [*open_, i.delivery == "refused"],
            "expired": [*open_, i.delivery.in_(("link", "sent", "unsure")), i.expires_at <= now],
            "unsure": [*open_, i.delivery == "unsure", live],
            "invited": [*open_, i.delivery.in_(("link", "sent")), live]}[status]


def counts(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    return {s: int(db.scalar(select(func.count()).select_from(WaitlistInvite).where(*_status_filter(s, now))) or 0)
            for s in STATUSES}


def listing(db: Session, status: str | None, limit: int, offset: int) -> list[dict[str, Any]]:
    now = utcnow()
    q = (select(WaitlistInvite, WaitlistEntry.email).outerjoin(WaitlistEntry, WaitlistEntry.id == WaitlistInvite.entry_id)
         .order_by(WaitlistInvite.created_at.desc(), WaitlistInvite.id))
    if status:
        q = q.where(*_status_filter(status, now))
    return [describe(inv, email, now) for inv, email in db.execute(q.limit(limit).offset(offset)).all()]


# ---- the member's own data -------------------------------------------------------------------------------------------

def _used_by(db: Session, user_id: str) -> WaitlistInvite | None:
    return db.scalar(select(WaitlistInvite).where(WaitlistInvite.used_by == user_id))


def export_for(db: Session, user_id: str) -> dict[str, Any]:
    """The invite this member used (their waitlist entry itself: membership.export)."""
    inv = _used_by(db, user_id)
    return {"invite": {"invited_at": _iso(inv.created_at), "used_at": _iso(inv.used_at)} if inv else None}


def forget(db: Session, user_id: str) -> None:
    """The member deleted their account: the invite keeps only the fact that it was used."""
    inv = _used_by(db, user_id)
    if inv is not None:
        inv.used_by = None
    db.flush()


# ---- anonymous launch totals (staffaudit/launch.py) --------------------------------------------------------------------

def confirmed_times(db: Session) -> list[datetime]:
    return list(db.scalars(select(WaitlistEntry.confirmed_at).where(WaitlistEntry.status == "confirmed",
                                                                    WaitlistEntry.confirmed_at.is_not(None))))


def sent_out(db: Session) -> list[tuple[datetime, str | None, bool]]:
    """Not counted: still waiting to be sent, refused, withdrawn before use, and used by someone who has since deleted
    their account (`forget` cleared the name)."""
    i = WaitlistInvite
    gone = i.entry_id.is_not(None) & WaitlistEntry.id.is_(None)
    rows = db.execute(select(i.created_at, i.used_by, gone).outerjoin(WaitlistEntry, WaitlistEntry.id == i.entry_id).where(or_(
        i.used_by.is_not(None),
        i.used_at.is_(None) & i.revoked_at.is_(None) & i.delivery.in_(("link", "sent", "unsure")))))
    return [(made, used_by, bool(left)) for made, used_by, left in rows]


def undelivered(db: Session) -> dict[str, Any]:
    i = WaitlistInvite
    n, oldest = db.execute(select(func.count(), func.min(i.created_at)).where(
        i.used_at.is_(None), i.revoked_at.is_(None), i.delivery.in_(("refused", "unsure")))).one()
    return {"count": int(n), "oldest_at": oldest}
