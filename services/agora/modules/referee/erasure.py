"""Everything that ends a referee session: erase the secrets, write the erasure record, expire, close, and clean up
after a deleted account. Erasing must work on every path, so nothing in here may fail because a neighbour (seal,
notifications, key service) is off or down."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import Text, cast, or_, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import keys
from .models import RefereeAudit, RefereeSecret, RefereeSession
from .parties import DELETED, actors

log = logging.getLogger("agora.referee")
OPEN = ("proposed", "approved")


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt  # noqa: UP017


def iso(dt: datetime | None) -> str | None:
    return aware(dt).isoformat() if dt else None  # type: ignore[union-attr]


def audit(db: Session, session_id: str, actor_id: str, action: str, data: dict | None = None) -> None:
    db.add(RefereeAudit(session_id=session_id, actor_id=actor_id, action=action, data=data or {}))


def secrets_of(db: Session, s: RefereeSession) -> list[RefereeSecret]:
    return list(db.execute(select(RefereeSecret).where(RefereeSecret.session_id == s.id)
                           .order_by(RefereeSecret.side)).scalars())


def lock(db: Session, session_id: str) -> RefereeSession | None:
    """The session row, locked for this transaction and freshly read: two people acting at once take turns."""
    return db.execute(select(RefereeSession).where(RefereeSession.id == session_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def tell(db: Session, s: RefereeSession, kind: str, title: str, sides: tuple[str, ...] = ("a", "b"),
         skip: tuple[str, ...] = ()) -> None:
    """Notify the people who act for these sides. The text never says anything about the material."""
    for side in sides:
        party = (s.a_kind, s.a_id) if side == "a" else (s.b_kind, s.b_id)
        if party[1] == DELETED:
            continue
        for u in actors(db, *party):
            if u not in skip:
                notify(db, u, kind, title, "", {"session_id": s.id})


# ---- time limits ---------------------------------------------------------------------------------------
def _days(env: str, default: int) -> int:
    try:
        return max(1, min(60, int(os.environ.get(env, str(default)))))
    except ValueError:
        return default


def deadline(status: str) -> datetime:
    """An unanswered proposal ends after 14 days, an agreed check (where secrets may already wait) after 7."""
    if status == "approved":
        return utcnow() + timedelta(days=_days("AGORA_REFEREE_SECRET_DAYS", 7))
    return utcnow() + timedelta(days=_days("AGORA_REFEREE_PROPOSAL_DAYS", 14))


def expires_at(s: RefereeSession) -> datetime | None:
    if s.status not in OPEN:
        return None
    if s.expires_at is not None:
        return aware(s.expires_at)
    days = _days("AGORA_REFEREE_SECRET_DAYS", 7) if s.status == "approved" else _days("AGORA_REFEREE_PROPOSAL_DAYS", 14)
    return aware(s.updated_at or s.created_at) + timedelta(days=days)  # type: ignore[operator]


def is_overdue(s: RefereeSession) -> bool:
    at = expires_at(s)
    return at is not None and at <= utcnow()


def expire(db: Session, s: RefereeSession) -> None:
    s.status = "expired"
    audit(db, s.id, "system", "expired")
    erase(db, s, "expired")
    tell(db, s, "referee.expired", "A Forgetful Referee check ran out of time and was erased")


def expire_due(db: Session) -> int:
    """Job: close and erase every open session past its time limit."""
    now = utcnow()
    ids = db.execute(select(RefereeSession.id).where(
        RefereeSession.status.in_(OPEN), or_(RefereeSession.expires_at.is_(None), RefereeSession.expires_at <= now))
        .order_by(RefereeSession.created_at).limit(500)).scalars().all()
    n = 0
    for sid in ids:
        s = lock(db, sid)
        if s is not None and is_overdue(s):
            expire(db, s)
            n += 1
    db.flush()
    return n


def close(db: Session, s: RefereeSession, actor_id: str, reason: str) -> None:
    """End an open session early and erase it. Both sides get the same plain words whatever the cause was."""
    s.status = "cancelled"
    audit(db, s.id, actor_id, "cancelled")
    erase(db, s, reason)
    tell(db, s, "referee.cancelled", "A Forgetful Referee check was cancelled and erased", skip=(actor_id,))
    db.flush()


# ---- erase ---------------------------------------------------------------------------------------------
def erase(db: Session, s: RefereeSession, reason: str) -> None:
    """Destroy the session's key in the KeyService (cryptographic erasure: backed-up copies of the ciphertext
    become unreadable), delete ciphertexts and wrapped keys, and write a sealed erasure record. The record goes to one
    side, so it carries no hash of either secret. If the key service is unreachable the columns are still cleared and
    the key destruction is retried by the `referee.destroy_pending_keys` job; the record says so."""
    secrets = secrets_of(db, s)
    for x in secrets:
        x.ciphertext = None
        x.nonce = None
        x.wrapped_dek = None
    key_gone = keys.destroy_session_key(s)
    now = utcnow()
    s.erased_at = now
    s.expires_at = None
    record = {"type": "referee.erasure/v3", "session_id": s.id, "reason": "closed" if reason != "after_run" else reason,
              "at": now.isoformat(), "runner": s.runner, "attested": s.attested, "question_version": s.version,
              "secrets_erased": len(secrets), "transcript_kept": False,
              "key_service": _key_service_name(), "key_destroyed": key_gone if s.key_ref else None}
    s.erasure_seal_id = _seal_record(db, s, record)
    audit(db, s.id, "system", "erased", {"seal_id": s.erasure_seal_id, "key_destroyed": key_gone})
    db.flush()


def _seal_record(db: Session, s: RefereeSession, record: dict) -> str | None:
    u = db.get(User, s.proposed_by)
    if u is None or u.status in ("deleted", "banned"):
        return None
    try:
        from agora.modules.seal import api as seal_api

        payload = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        with db.begin_nested():
            return str(seal_api.seal_payload(db, s.proposed_by, payload, "referee.erasure",
                                             meta={"record": record})["seal_id"])
    except Exception as exc:  # noqa: BLE001 - the seal module may be off or down; the secrets are erased either way
        log.warning("referee erasure record was not sealed (%s)", type(exc).__name__)
        return None


def _key_service_name() -> str:
    from agora.core.crypto import get_key_service

    try:
        return get_key_service().name
    except Exception:  # noqa: BLE001 - only a label in the record
        return "unavailable"


# ---- people leaving ------------------------------------------------------------------------------------
def _open_with(db: Session, kind: str, pid: str) -> list[RefereeSession]:
    ids = db.execute(select(RefereeSession.id).where(
        RefereeSession.status.in_(OPEN),
        or_((RefereeSession.a_kind == kind) & (RefereeSession.a_id == pid),
            (RefereeSession.b_kind == kind) & (RefereeSession.b_id == pid)))).scalars().all()
    return [s for i in ids if (s := lock(db, i)) is not None and s.status in OPEN]


def close_for_party(db: Session, kind: str, pid: str, reason: str) -> int:
    rows = _open_with(db, kind, pid)
    for s in rows:
        close(db, s, pid if kind == "user" else "system", reason)
    return len(rows)


def close_between(db: Session, blocker: str, other: str) -> int:
    """After a block: the same event as an ordinary cancel by `blocker`, so it does not announce the block."""
    n = 0
    for s in _open_with(db, "user", blocker):
        if {s.a_id, s.b_id} == {blocker, other} and s.a_kind == s.b_kind == "user":
            close(db, s, blocker, "cancelled")
            n += 1
    return n


def delete_user(db: Session, user_id: str) -> None:
    """Erase the account's open checks, its hashes, and its id everywhere. The other side keeps its own answers."""
    close_for_party(db, "user", user_id, "party_left")
    party = or_((RefereeSession.a_kind == "user") & (RefereeSession.a_id == user_id),
                (RefereeSession.b_kind == "user") & (RefereeSession.b_id == user_id))
    mine = list(db.execute(select(RefereeSession).where(party)).scalars())
    for s in mine:
        side = "a" if s.a_kind == "user" and s.a_id == user_id else "b"
        for x in secrets_of(db, s):
            if x.side == side:
                db.delete(x)
        if side == "a":
            s.a_id = DELETED
        else:
            s.b_id = DELETED
        if s.a_id == s.b_id == DELETED:
            for a in db.execute(select(RefereeAudit).where(RefereeAudit.session_id == s.id)).scalars():
                db.delete(a)
            for x in secrets_of(db, s):
                db.delete(x)
            db.delete(s)
    db.flush()
    for s in db.execute(select(RefereeSession).where(RefereeSession.proposed_by == user_id)).scalars():
        s.proposed_by = DELETED
        if s.a_kind == "user":
            s.purpose = ""
    groups = _groups_ever(db, user_id)
    touched = or_(RefereeSession.a_id.in_(groups), RefereeSession.b_id.in_(groups),
                  RefereeSession.id.in_([s.id for s in mine]),
                  cast(RefereeSession.approvals, Text).contains(user_id, autoescape=True))
    for s in db.execute(select(RefereeSession).where(touched)).scalars():
        if user_id in (s.approvals or {}).values():
            s.approvals = {k: DELETED if v == user_id else v for k, v in s.approvals.items()}
        if s.status in OPEN and any(k == "group" and not actors(db, k, p)
                                    for k, p in ((s.a_kind, s.a_id), (s.b_kind, s.b_id))):
            close(db, s, "system", "party_left")
    for x in db.execute(select(RefereeSecret).where(RefereeSecret.submitted_by == user_id)).scalars():
        x.submitted_by = DELETED
    for a in db.execute(select(RefereeAudit).where(RefereeAudit.actor_id == user_id)).scalars():
        a.actor_id = DELETED
    db.flush()


def _groups_ever(db: Session, user_id: str) -> list[str]:
    from agora.core.models import GroupMember

    return list(db.execute(select(GroupMember.group_id).where(GroupMember.user_id == user_id)).scalars())


def export_user(db: Session, user_id: str) -> dict:
    """What this account did here. The secrets are gone after a run; while one waits it is only counted, never read."""
    sessions = list(db.execute(select(RefereeSession).where(or_(
        RefereeSession.proposed_by == user_id,
        (RefereeSession.a_kind == "user") & (RefereeSession.a_id == user_id),
        (RefereeSession.b_kind == "user") & (RefereeSession.b_id == user_id),
        RefereeSession.id.in_(select(RefereeSecret.session_id).where(RefereeSecret.submitted_by == user_id)),
    )).order_by(RefereeSession.created_at)).scalars())
    secrets = db.execute(select(RefereeSecret).where(RefereeSecret.submitted_by == user_id)).scalars()
    acts = db.execute(select(RefereeAudit).where(RefereeAudit.actor_id == user_id)
                      .order_by(RefereeAudit.created_at)).scalars()
    return {
        "sessions": [{"session_id": s.id, "status": s.status, "purpose": s.purpose, "questions": s.questions,
                      "answers": s.answers, "created_at": iso(s.created_at), "ran_at": iso(s.ran_at),
                      "erased_at": iso(s.erased_at)} for s in sessions],
        "submitted": [{"session_id": x.session_id, "sha256": x.sha256, "still_held": x.ciphertext is not None,
                       "at": iso(x.created_at)} for x in secrets],
        "actions": [{"session_id": a.session_id, "action": a.action, "at": iso(a.created_at)} for a in acts],
    }


def answered(db: Session, s: RefereeSession) -> None:
    tell(db, s, "referee.answered", "The Forgetful Referee answered")
    events.publish(db, "referee.answered", {"session_id": s.id, "origin": s.origin, "origin_ref": s.origin_ref})
