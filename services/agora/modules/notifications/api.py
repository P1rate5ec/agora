"""Functions other modules may call."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import actors, batching, emailer, hidden, mail, notices, service
from .models import NotificationItem, NotificationPreference, PushDevice


def unread_count(db: Session, user_id: str) -> int:
    return service.unread_count(db, user_id)


def listening(db: Session, user_ids: Iterable[str], kind: str, now: datetime | None = None) -> set[str]:
    """Those of `user_ids` who would get a notification of `kind` now: they did not pause everything and at least one
    channel is on for it. For jobs that make up news themselves: whoever is left out can be asked again later."""
    ids, now = set(user_ids), now or utcnow()
    if not ids or hidden.kind_hidden(kind):
        return set()
    rows = db.scalars(select(NotificationPreference).where(NotificationPreference.user_id.in_(ids)))
    prefs = {p.user_id: p for p in rows}
    return {uid for uid in ids if service.paused_until(prefs.get(uid), now) is None
            and ((f := service.flags_for(prefs.get(uid), kind))["in_app"] or f["push"]
                 or notices.wants_email(prefs.get(uid), kind))}


def mark_module_read(db: Session, module: str, before: datetime) -> int:
    """A module that was off is switched on again (core.release_resume): what it told members before `before` comes back
    to their list, but as read. Returns how many."""
    done = db.execute(update(NotificationItem).where(
        NotificationItem.read_at.is_(None), NotificationItem.created_at < before,
        hidden.module_clause(NotificationItem.kind, module)).values(read_at=utcnow())
        .execution_options(synchronize_session=False))
    return int(done.rowcount or 0)


def unread_of_module(db: Session, module: str) -> int:
    """How many unread notifications of this module are stored, over all members."""
    return db.scalar(select(func.count()).select_from(NotificationItem).where(
        NotificationItem.read_at.is_(None), hidden.module_clause(NotificationItem.kind, module))) or 0


def language_of(db: Session, user_id: str) -> str | None:
    """en | fr when the member chose the language Agora writes to them in, else None."""
    return db.scalar(select(NotificationPreference.language).where(NotificationPreference.user_id == user_id))


def export_user_data(db: Session, user_id: str) -> dict:
    """Everything stored about the user here (push tokens are redacted to a short suffix)."""
    items = db.execute(select(NotificationItem).where(NotificationItem.user_id == user_id)
                       .order_by(NotificationItem.created_at)).scalars().all()
    prefs = db.execute(select(NotificationPreference).where(NotificationPreference.user_id == user_id)).scalar_one_or_none()
    devices = db.execute(select(PushDevice).where(PushDevice.user_id == user_id)).scalars().all()
    return {
        "notifications": [{"id": i.id, "kind": i.kind, "title": i.title, "body": i.body,
                           "data": {k: v for k, v in (i.data or {}).items() if k not in batching.INSIDE},
                           "source": i.source, "read_at": i.read_at.isoformat() if i.read_at else None,
                           "created_at": i.created_at.isoformat()} for i in items],
        "preferences": None if prefs is None else {
            "kinds": prefs.kinds, "quiet_start": prefs.quiet_start, "quiet_end": prefs.quiet_end,
            "timezone": prefs.timezone, "push_include_body": prefs.push_include_body,
            "paused_until": prefs.paused_until.isoformat() if prefs.paused_until else None,
            "email_include_body": prefs.email_include_body, "email_opt_out": prefs.email_opt_out,
            "digest_every": prefs.digest_every, "language": prefs.language, "list_seen_at": prefs.list_seen_at.isoformat() if prefs.list_seen_at else None},
        "devices": [{"platform": d.platform, "app_version": d.app_version, "token_suffix": d.token[-6:],
                     "registered_at": d.created_at.isoformat()} for d in devices],
    }


def process_outbox(db: Session) -> dict[str, int]:
    """Job function (every minute): send due pushes and due e-mails (security notices, notices, digests, retries)."""
    stats = service.process_outbox(db, durable=True)  # commits per row inside the worker (claims, then results)
    stats.update({f"email_{k}": v for k, v in mail.process_email_outbox(db, durable=True).items()})
    return stats


def send_digests(db: Session, now=None) -> dict[str, int]:
    """Job function (hourly): queue each member's daily or weekly e-mail digest (sent by process_outbox)."""
    return mail.send_digests(db, now=now)


def send_operator_mail(to: str, subject: str, text: str, key: str = "") -> None:
    """Send one message to a configured staff address (staff alerts), now. Raises when it was not sent: the caller's
    side effect retries. `key` makes the Message-ID stable, so a retry is the same message."""
    emailer.get_email_sender().send(emailer.Email(to, subject, text, {"Auto-Submitted": "auto-generated"},
                                                  idempotency_key=key))


def prune_items(db: Session, now=None) -> dict[str, int]:
    """Job (daily): notification retention and clearing of legacy stored chat text (audit N12)."""
    return service.prune_items(db, now=now)


PERIODIC_JOBS = [("notifications.email_digest", send_digests, 3600), ("notifications.prune_items", prune_items, 86400)]


def reading_times(db: Session) -> list[tuple[str, datetime]]:
    """(member id, when) for each in-app notification a member opened or marked read, for the anonymous launch totals (staffaudit/launch.py).
    Never which notification. Items are deleted after pushprivacy.RETENTION_DAYS, so this reaches back that far."""
    return [(u, at) for u, at in db.execute(select(NotificationItem.user_id, NotificationItem.read_at)
                                            .where(NotificationItem.read_at.is_not(None)).distinct())]


def mail_health(db: Session) -> dict:
    """Is member e-mail leaving Agora? Counts, times and an error class only (mail.health)."""
    return mail.health(db)


def recent(db: Session, user_id: str, limit: int = 20, unread_only: bool = False) -> list[dict]:
    """The member's newest in-app notifications (for agent tools): kind, title, read_at, created_at, and `data`
    holding only the non-content ids an agent can act on (approval_id, task_id) when present, never other fields.
    The same items as the member's own list: none of a switched-off feature, and neutral where it names someone they
    may no longer see."""
    items = service.list_items(db, user_id, unread_only=unread_only, limit=limit)
    names = actors.names_for(db, user_id, items)
    return [{"kind": i.kind, "title": actors.view(user_id, i.kind, i.title, "", i.data, names)["title"],
             "read_at": i.read_at.isoformat() if i.read_at else None,
             "created_at": i.created_at.isoformat(), "data": _agent_ids(i.data)} for i in items]


AGENT_IDS = ("approval_id", "task_id")


def _agent_ids(data: object) -> dict[str, str]:
    if not isinstance(data, dict):
        return {}
    return {k: data[k] for k in AGENT_IDS if isinstance(data.get(k), str)}


def forget_push_devices(db: Session, user_id: str) -> int:
    """"Sign out everywhere" (third-pass audit N6): drop every push registration of the member, so a lost phone or a
    shared browser stops getting their notifications. Each app registers again at its next sign-in."""
    from sqlalchemy import delete

    n = db.execute(delete(PushDevice).where(PushDevice.user_id == user_id)
                   .execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    return int(n)


def delete_items(db: Session, user_id: str, kind: str, data_match: dict | None = None) -> int:
    """Delete the member's stored items of `kind` whose data holds every key/value of `data_match` (used to undo
    test-only seeding). Returns how many were deleted."""
    rows = db.execute(select(NotificationItem).where(NotificationItem.user_id == user_id,
                                                     NotificationItem.kind == kind)).scalars().all()
    gone = [r for r in rows if all((r.data or {}).get(k) == v for k, v in (data_match or {}).items())]
    from .models import PushOutbox

    if gone:  # and their queued pushes
        for p in db.execute(select(PushOutbox).where(PushOutbox.item_id.in_([r.id for r in gone]))).scalars():
            db.delete(p)
    for r in gone:
        db.delete(r)
    db.flush()
    return len(gone)


def opted_out_of(db: Session, module: str, since: datetime) -> int:
    """How many members have turned off this module's notices (in the app or on the phone) and saved their settings in
    or after `since`. A number only."""
    from sqlalchemy import select

    from .models import NotificationPreference as P

    n = 0
    for kinds in db.scalars(select(P.kinds).where(P.updated_at >= since)):
        n += any((key == module or key.startswith(f"{module}."))
                 and (flags.get("in_app") is False or flags.get("push") is False)
                 for key, flags in (kinds or {}).items())
    return n
