"""Tell staff that work is waiting: reports, appeals, support tickets, privacy requests.

Counts and links only, never what somebody wrote and never a member's name: an in-app notice (kind `staffaudit.alert`)
to every staff member, and an e-mail to each address in AGORA_STAFF_ALERT_EMAILS (comma-separated, empty = none).

The job runs every minute and sends at most:
- urgent: reports where a person may be in danger (moderation.service.URGENT_REASONS) on the next pass, then at most
  every URGENT_GAP while more arrive;
- batch: everything else that is new; the first item after a quiet time is told at once, what follows is collected for
  AGORA_STAFF_ALERT_BATCH_MINUTES (default 30);
- reminder: once a day while a privacy request is near or past its deadline, a report has been open longer than
  AGORA_STAFF_REPORT_OVERDUE_HOURS (default 48), or an e-mailed support reply was given up.

Who is staff: accounts with the admin flag, and people whose moderator or admin role showed in a staff action of the last
STAFF_DAYS days. The moderator role lives in the sign-in service, not in this database, so a moderator who has never
opened a staff page is not known here (the e-mail addresses cover that)."""
from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.core.meetings import web_url
from agora.core.models import User
from agora.core.notify import notify

from .models import AlertState, StaffAccess

KIND = "staffaudit.alert"
EMAIL_KIND = "staffaudit.alert_email"
LAG = timedelta(seconds=10)  # a report still being saved is counted by the next pass, never skipped
URGENT_GAP = timedelta(minutes=5)
REMIND_EVERY = timedelta(hours=24)
STAFF_DAYS = 30
REPORTS, APPEALS, TICKETS = "/moderation", "/moderation?tab=appeals", "/support-queue"
# (count key, one, many, page)
BATCH_LINES = (
    ("reports_new", "new report", "new reports", REPORTS),
    ("appeals_new", "new appeal", "new appeals", APPEALS),
    ("privacy_new", "privacy request waiting", "privacy requests waiting", TICKETS),
    ("tickets_new", "support ticket waiting", "support tickets waiting", TICKETS),
)
REMINDER_LINES = (
    ("privacy_overdue", "privacy request past its deadline", "privacy requests past their deadline", TICKETS),
    ("privacy_due_soon", "privacy request due within 7 days", "privacy requests due within 7 days", TICKETS),
    ("reports_overdue", "report open too long", "reports open too long", REPORTS),
    ("replies_failed", "support reply that could not be e-mailed", "support replies that could not be e-mailed", TICKETS),
)
URGENT_LINES = (("urgent_new", "report where someone may be in danger", "reports where someone may be in danger", REPORTS),)


def _number(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, "") or default))
    except ValueError:
        return default


def batch_every() -> timedelta:
    return timedelta(minutes=_number("AGORA_STAFF_ALERT_BATCH_MINUTES", 30))


def overdue_hours() -> int:
    return _number("AGORA_STAFF_REPORT_OVERDUE_HOURS", 48)


def addresses() -> list[str]:
    """AGORA_STAFF_ALERT_EMAILS: plain addresses, each once; anything else is left out."""
    parts = (p.strip() for p in os.environ.get("AGORA_STAFF_ALERT_EMAILS", "").split(","))
    return list(dict.fromkeys(p for p in parts if p.count("@") == 1 and not any(c.isspace() or c in "<>;" for c in p)))


def staff_ids(db: Session, now: datetime) -> list[str]:
    acted = select(StaffAccess.staff_user_id).where(StaffAccess.role.in_(("admin", "moderator")),
                                                    StaffAccess.at > now - timedelta(days=STAFF_DAYS))
    return list(db.scalars(select(User.id).where(User.is_admin.is_(True) | User.id.in_(acted), User.status == "active",
                                                 User.is_agent.is_(False)).order_by(User.id)))


def _state(db: Session, name: str) -> AlertState | None:
    return db.scalar(select(AlertState).where(AlertState.name == name))


def _at(db: Session, name: str) -> datetime | None:
    row = _state(db, name)
    if row is None:
        return None
    return row.at if row.at.tzinfo else row.at.replace(tzinfo=UTC)


def _mark(db: Session, name: str, at: datetime) -> None:
    row = _state(db, name)
    if row is None:
        db.add(AlertState(name=name, at=at))
    else:
        row.at = at
    db.flush()


def _work(db: Session, since: datetime | None, now: datetime) -> dict[str, int]:
    from agora.modules.moderation import api as moderation
    from agora.modules.support import api as support

    return {**moderation.open_work(db, since, now, overdue_hours()), **support.open_work(db, since, now)}


def _lines(table: tuple, work: dict[str, int]) -> list[tuple[str, str]]:
    return [(f"{work[key]} {one if work[key] == 1 else many}", page) for key, one, many, page in table if work.get(key)]


def _key(address: str) -> str:
    return hashlib.sha256(address.lower().encode()).hexdigest()[:16]


def _tell(db: Session, now: datetime, lead: str, lines: list[tuple[str, str]]) -> None:
    title = lead + ", ".join(text for text, _ in lines)
    for uid in staff_ids(db, now):
        notify(db, uid, "staffaudit.alert", title[:300], "", {"link": lines[0][1]})
    text = "\n".join([f"{lead or 'Waiting for staff:'}".strip(), "",
                      *(f"- {text}: {web_url()}{page}" for text, page in lines), "",
                      f"Everything on one page: {web_url()}/staff-today", "",
                      "This message carries counts only. Sign in to see the details.", "",
                      "-- ", "Agora staff alert (AGORA_STAFF_ALERT_EMAILS)"]) + "\n"
    ref = hashlib.sha256(f"{now.isoformat()}|{title}".encode()).hexdigest()[:24]  # two alerts never share a Message-ID
    for address in addresses():  # the row names the address by hash: the address itself is configuration
        sideeffects.enqueue(db, EMAIL_KIND, {"to": _key(address), "ref": ref, "text": text,
                                             "subject": f"Agora staff: {title}"[:200]})


@sideeffects.handler(EMAIL_KIND)
def _send_email(db: Session, payload: dict[str, Any]) -> None:
    from agora.modules.notifications import api as notifications

    to = next((a for a in addresses() if _key(a) == payload.get("to")), None)
    if to is None:
        return  # removed from the configuration since
    notifications.send_operator_mail(to, str(payload["subject"]), str(payload["text"]),
                                     key=f"staff-{payload['ref']}-{payload['to']}")


def run(db: Session, now: datetime | None = None) -> dict[str, int]:
    """One pass of the job. Returns how many alerts of each kind were sent."""
    now = now or utcnow()
    upto, out = now - LAG, {"urgent": 0, "batch": 0, "reminder": 0}

    def once(name: str, every: timedelta, lead: str, table: tuple, at: datetime, only_new: bool = True) -> None:
        since = _at(db, name)
        if since is not None and at - since < every:
            return
        lines = _lines(table, _work(db, since if only_new else None, at))
        if lines:
            _tell(db, now, lead, lines)
            _mark(db, name, at)
            out[name] = 1

    once("urgent", URGENT_GAP, "Urgent: ", URGENT_LINES, upto)
    once("batch", batch_every(), "", BATCH_LINES, upto)
    once("reminder", REMIND_EVERY, "Reminder: ", REMINDER_LINES, now, only_new=False)
    return out
