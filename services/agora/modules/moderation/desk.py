"""What the staff screens show about reports: the queue with what is needed to decide, the reported words on request, and
what waits for a second person. Reading only; decisions are in reports.py and service.py."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.ids import utcnow
from agora.core.models import User

from . import content, reports, service, staff_actions
from .models import Appeal, ModAction, Report

WATCH_WINDOW = timedelta(days=180)  # what counts as "again"


@dataclass(frozen=True)
class Waiting:
    """Work a feature leaves for staff outside the report queue (in the module's reportable.py, as WAITING)."""

    label: str  # "Organisations to check"
    model: Any
    where: Callable[[], Iterable[Any]]
    admin: bool = False  # only an admin can do it
    href: str = ""  # default: the feature's tab under Feature queues
    since: str = "created_at"


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def history(db: Session, user_ids: Iterable[str]) -> dict[str, dict[str, int]]:
    """{user_id: {reports, removed, warned, suspended}} of the last half year: is this the first time?"""
    ids = {u for u in user_ids if u}
    out: dict[str, dict[str, int]] = {u: {"reports": 0, "removed": 0, "warned": 0, "suspended": 0} for u in ids}
    if not ids:
        return out
    since = utcnow() - WATCH_WINDOW
    for uid, n in db.execute(select(Report.target_user_id, func.count()).where(
            Report.target_user_id.in_(ids), Report.source != staff_actions.STAFF_SOURCE, Report.created_at >= since)
            .group_by(Report.target_user_id)):
        out[uid]["reports"] = int(n)
    names = {"remove_content": "removed", "warn": "warned", "suspend": "suspended", "ban": "suspended", "freeze": "suspended"}
    # A decision that was overturned does not count against anybody.
    for uid, kind, n in db.execute(select(ModAction.user_id, ModAction.kind, func.count()).where(
            ModAction.user_id.in_(ids), ModAction.created_at >= since,
            ModAction.id.not_in(select(Appeal.action_id).where(Appeal.status == "overturned")))
            .group_by(ModAction.user_id, ModAction.kind)):
        if kind in names:
            out[uid][names[kind]] += int(n)
    return out


def enrich(db: Session, rows: list[Report], overdue_hours: int = 48) -> list[dict[str, Any]]:
    """What to add to each report in the queue: {label, urgent, overdue, same, author_hidden, author_name, history}.
    `same`: how many other undecided reports are about the same thing (they are decided together)."""
    keys = {(r.target_kind, r.target_id) for r in rows}
    counts: dict[tuple[str, str], int] = {}
    if keys:
        for kind, target, n in db.execute(select(Report.target_kind, Report.target_id, func.count()).where(
                Report.status != "resolved", Report.source != staff_actions.STAFF_SOURCE, Report.target_id.in_({t for _, t in keys}))
                .group_by(Report.target_kind, Report.target_id)):
            counts[(kind, target)] = int(n)
    past = history(db, (r.target_user_id or "" for r in rows))
    ids = {r.target_user_id for r in rows if r.target_user_id}
    names = dict(db.execute(select(User.id, User.display_name).where(User.id.in_(ids))).all()) if ids else {}
    now, out = utcnow(), []
    for r in rows:
        hidden = content.hides_author(db, r)
        uid = r.target_user_id or ""
        out.append({
            "label": content.label(r.target_kind, r.target_id), "urgent": r.reason in service.URGENT_REASONS,
            "overdue": r.status != "resolved" and _aware(r.created_at) <= now - timedelta(hours=overdue_hours),
            "same": max(0, counts.get((r.target_kind, r.target_id), 1) - 1), "has_author": bool(uid), "author_hidden": hidden,
            "author_name": None if hidden or not uid else (names.get(uid) or "Member"), "history": past.get(uid)})
    return out


def second_person(db: Session, viewer_id: str) -> list[dict[str, Any]]:
    """Decisions that one person cannot finish: {kind, report_id | appeal_id, since, mine, expires_at}. `mine`: the
    viewer took the first step, so somebody else has to take the second."""
    out: list[dict[str, Any]] = []
    for r in db.scalars(select(Report).where(Report.status == reports.AWAITING).order_by(Report.proposed_at)):
        ends = _aware(r.proposed_at) + staff_actions.PROPOSAL_TTL if r.source == staff_actions.STAFF_SOURCE and r.proposed_at else None
        if ends is not None and ends <= utcnow():
            continue  # it lapsed; the next step on the account closes it
        out.append({"kind": r.proposed_action or "", "report_id": r.id, "appeal_id": None, "user_id": r.target_user_id,
                    "since": _aware(r.proposed_at or r.created_at).isoformat(), "mine": r.proposed_by == viewer_id,
                    "expires_at": ends.isoformat() if ends else None})
    for ap, act in db.execute(select(Appeal, ModAction).join(ModAction, ModAction.id == Appeal.action_id)
                              .where(Appeal.status == "open").order_by(Appeal.created_at)):
        rep = db.get(Report, act.report_id) if act.report_id else None
        if viewer_id in (act.actor_id, act.user_id, rep.proposed_by if rep is not None else None):
            out.append({"kind": "appeal", "report_id": None, "appeal_id": ap.id, "user_id": ap.user_id,
                        "since": _aware(ap.created_at).isoformat(), "mine": True, "expires_at": None})
    return out


def feature_work(db: Session, admin: bool) -> list[dict[str, Any]]:
    """Counts and ages of what each running feature leaves for staff: [{module, label, count, oldest_at, href}]."""
    out = []
    for module, items in content.waiting_lists().items():
        if not release.is_running(module):
            continue
        for w in items:
            if w.admin and not admin:
                continue
            since = getattr(w.model, w.since)
            n, oldest = db.execute(select(func.count(), func.min(since)).select_from(w.model).where(*w.where())).one()
            out.append({"module": module, "label": w.label, "count": int(n), "oldest_at": _aware(oldest).isoformat() if oldest else None,
                        "href": w.href or f"/feature-queues?tab={module}"})
    return out
