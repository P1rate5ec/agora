"""Functions other modules may call. See README.md.

    from agora.modules.staffaudit import api as staffaudit
    staffaudit.record(db, p, "account.ban", [user_id], ("user", user_id), body.reason)
    return staffaudit.audited(db, p, "favorloops.review_queue", svc.review_queue(db))   # subjects read from result
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any, TypeVar

from fastapi import Depends
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_admin, require_moderator
from agora.core.errors import Forbidden

from . import service
from .models import StaffAccess
from .service import Resource, two_person_on  # noqa: F401  (re-exported)

T = TypeVar("T")


def staff_human(p: Principal = Depends(require_moderator)) -> Principal:
    """Route dependency: a moderator (or admin) who is a person. Staff work is never done by an AI agent."""
    if p.is_agent:
        raise Forbidden("AI agents cannot do this; a human staff member must")
    return p


def admin_human(p: Principal = Depends(require_admin)) -> Principal:
    """Route dependency: an admin who is a person."""
    if p.is_agent:
        raise Forbidden("AI agents cannot do this; a human admin must")
    return p


def record(db: Session, principal: Principal, action: str, subject_ids: Iterable[str | None] = (),
           resource: Resource = None, reason: str = "") -> StaffAccess:
    """Append a staff access row (same transaction as the request). `resource` is (type, id), "type:id" or None.
    Ids in `subject_ids` that are not users are ignored."""
    return service.record(db, principal, action, subject_ids, resource, reason)


def audited(db: Session, principal: Principal, action: str, result: T, resource: Resource = None, reason: str = "",
            subject_ids: Iterable[str | None] = ()) -> T:
    """Record an access whose subjects are the member ids found in `result` (keys like user_id, reporter_id,
    *_user_id) plus `subject_ids`, then return `result` unchanged. Lets a staff route add auditing in one line."""
    subjects = set(service.collect_subject_ids(result)) | {s for s in subject_ids if s}
    service.record(db, principal, action, subjects, resource, reason)
    return result


def break_glass(db: Session, principal: Principal, action: str, subject_ids: Iterable[str], resource: Resource,
                reason: str, grant_id: str | None = None) -> StaffAccess:
    """Call FIRST in any staff route that shows member private content (messages, vault, manuscripts, exports).
    Raises 400 without a reason (>= 10 chars) and, when AGORA_STAFF_TWO_PERSON=1, 403 without an approved,
    unexpired grant (POST /v1/staffaudit/break-glass, approved by a different human staff member)."""
    return service.break_glass(db, principal, action, subject_ids, resource, reason, grant_id)


def accesses_for(db: Session, user_id: str) -> list[dict[str, Any]]:
    """What GET /v1/staffaudit/me returns (for the account export)."""
    return service.for_member(db, user_id)


def dead_letter_watch(db: Session) -> dict[str, Any]:
    """Job: warn in the log (kinds and counts only) while dead side-effect rows exist; alert on this log line.
    The admin view is GET /v1/staffaudit/outbox/dead."""
    import logging

    from . import outbox_admin

    kinds = outbox_admin.dead_counts(db)
    if kinds:
        logging.getLogger("agora.staffaudit").warning("dead side-effect rows: %s",
                                                      {k["kind"]: k["dead"] for k in kinds})
    return {"dead": sum(k["dead"] for k in kinds)}


def staff_alerts(db: Session, now=None) -> dict[str, int]:
    """Job (every minute): tell staff that reports, appeals, tickets or privacy requests wait (alerts.py)."""
    from . import alerts

    return alerts.run(db, now=now)


def launch_figures(db: Session, now=None) -> dict[str, Any]:
    """Job (hourly, counts once a day): the anonymous totals of the staff "Launch" page (launch.py)."""
    from . import launch

    return launch.refresh(db, now=now)


def feature_weeks(db: Session, now=None) -> dict[str, int]:
    """Job: close finished first weeks of switched-on features (health.py)."""
    from . import health

    return health.close_weeks(db, now)


PERIODIC_JOBS = [("staffaudit.feature_weeks", feature_weeks, 86400),
                 ("staffaudit.dead_letter_watch", dead_letter_watch, 900), ("staffaudit.alerts", staff_alerts, 60),
                 ("staffaudit.launch_figures", launch_figures, 3600)]
