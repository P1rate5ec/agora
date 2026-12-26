"""What one person has to look at today, on one screen: every queue with its age, what is late, and what cannot be
finished alone. Counts, times and links only; the queues themselves show the content."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.ids import utcnow

from . import alerts, launch_view, service
from .launch import _ask, aware

# key of launch_view.health -> (label, page, days until it is late, only an admin can act)
QUEUES: dict[str, tuple[str, str, float | None, bool]] = {
    "reports": ("Reports", "/moderation", None, False),  # late after AGORA_STAFF_REPORT_OVERDUE_HOURS
    "appeals": ("Appeals", "/moderation?tab=appeals", 7, False),
    "privacy": ("Privacy requests", "/support-queue", 21, False),  # the law gives 30 days
    "tickets": ("Support messages", "/support-queue", 3, False),
    "replies_failed": ("Support replies that did not arrive", "/support-queue", 0, False),
    "setup_failed": ("Accounts that could not be set up", "/operations?tab=accounts", 0, False),
    "invites_undelivered": ("Invitations that did not arrive", "/waitlist-staff", 1, False),
    "mail_waiting": ("E-mails still trying to go out", "/operations?tab=launch", 1, False),
    "deliveries_dead": ("Changes that did not reach chat or the feed", "/operations?tab=delivery", 0, True),
    "page_errors": ("Page errors in the last 7 days", "/operations?tab=errors", None, False),
    "feedback": ("Feedback", "/support-queue", None, False),
}
FEATURE_DAYS = 3


def _late(oldest: str | None, days: float | None, now: datetime) -> bool:
    return bool(oldest and days is not None and aware(datetime.fromisoformat(oldest)) <= now - timedelta(days=days))


def today(db: Session, p: Principal, now: datetime | None = None) -> dict[str, Any]:
    """{checked_at, queues: [{key, label, count, oldest_at, late, href}], features: [...], second_person: [...],
    staff: how many people Agora knows as staff, safeguards: {freeze, evidence, pictures}}."""
    from agora.modules.moderation import api as moderation

    now, admin = now or utcnow(), "admin" in p.roles
    found = {i["key"]: i for i in launch_view.health(db, now)["items"]}
    hours = alerts.overdue_hours()
    queues = []
    for key, (label, href, days, only_admin) in QUEUES.items():
        item = found.get(key)
        if item is None or (only_admin and not admin):
            continue
        queues.append({"key": key, "label": label, "count": item["count"], "oldest_at": item["oldest_at"], "href": href,
                       "late": _late(item["oldest_at"], hours / 24 if key == "reports" else days, now)})
    urgent = _ask(lambda: moderation.open_work(db, None, now), {}).get("urgent_new", 0)
    features = [{**f, "late": _late(f["oldest_at"], FEATURE_DAYS, now)}
                for f in _ask(lambda: moderation.feature_work(db, admin), [])]
    waiting = list(_ask(lambda: moderation.second_person(db, p.user_id), []))
    waiting += [{"kind": "access", "report_id": None, "appeal_id": None, "user_id": None, "since": aware(g.created_at).isoformat(),
                 "mine": g.requester_id == p.user_id, "expires_at": aware(g.expires_at).isoformat()} for g in service.pending(db)]
    return {"checked_at": now.isoformat(), "queues": queues, "urgent": int(urgent), "features": features, "second_person": waiting,
            "staff": len({*alerts.staff_ids(db, now), p.user_id}), "report_hours": hours,
            "safeguards": _ask(lambda: moderation.safeguards(db), {"freeze": False, "evidence": False, "pictures": False})}
