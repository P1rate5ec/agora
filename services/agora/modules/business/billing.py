"""Plans, plan requests and expiry. No money moves here: staff set a plan once it has been invoiced."""
from __future__ import annotations

import calendar
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.events import publish
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import plans as P
from .models import BusinessOrg, BusinessPlanRequest, BusinessSeat
from .safety import aware

CYCLES = {"monthly": 1, "annual": 12}


def add_months(start: datetime, months: int) -> datetime:
    """Same day next month (or year), clamped to the end of shorter months."""
    year, month = divmod(start.month - 1 + months, 12)
    year, month = start.year + year, month + 1
    return start.replace(year=year, month=month, day=min(start.day, calendar.monthrange(year, month)[1]))


def effective_plan(org: BusinessOrg, now: datetime | None = None) -> str:
    """The plan in force: an ended paid plan counts as the free base plan even before the daily job runs."""
    until = aware(org.plan_until)
    if until is not None and until <= (now or utcnow()):
        return P.DEFAULT_PLAN[org.kind]
    return org.plan


def limits(org: BusinessOrg) -> dict[str, Any]:
    return P.plan(effective_plan(org))


def verified_badge(org: BusinessOrg) -> bool:
    return bool(org.verified and limits(org)["verified_badge"])


def _owners(db: Session, org_id: str) -> list[str]:
    return list(db.scalars(select(BusinessSeat.user_id).where(
        BusinessSeat.org_id == org_id, BusinessSeat.role == "owner", BusinessSeat.accepted.is_(True))))


def _pending(db: Session, org_id: str) -> list[BusinessPlanRequest]:
    return list(db.scalars(select(BusinessPlanRequest).where(
        BusinessPlanRequest.org_id == org_id, BusinessPlanRequest.status == "pending")))


def request_view(r: BusinessPlanRequest) -> dict[str, Any]:
    return {"id": r.id, "plan": r.plan, "cycle": r.billing_cycle, "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None}


def pending_request(db: Session, org_id: str) -> dict[str, Any] | None:
    rows = _pending(db, org_id)
    return request_view(rows[-1]) if rows else None


def request_plan(db: Session, org: BusinessOrg, user_id: str, plan: str, cycle: str) -> BusinessPlanRequest:
    """One pending request per organisation: a new one replaces the old."""
    if plan not in P.PLANS or org.kind not in P.plan(plan)["kinds"]:
        raise BadRequest("that plan is not available for this kind of organisation")
    if cycle not in CYCLES:
        raise BadRequest("cycle must be monthly or annual")
    for old in _pending(db, org.id):
        old.status = "cancelled"
    req = BusinessPlanRequest(org_id=org.id, requested_by=user_id, plan=plan, billing_cycle=cycle)
    db.add(req)
    db.flush()
    publish(db, "business.plan_requested", {"org_id": org.id, "plan": plan, "cycle": cycle})
    return req


def cancel_request(db: Session, org: BusinessOrg) -> None:
    rows = _pending(db, org.id)
    if not rows:
        raise NotFound("there is no pending plan request")
    for r in rows:
        r.status = "cancelled"
    db.flush()


def reject_request(db: Session, request_id: str, reason: str) -> BusinessPlanRequest:
    r = db.get(BusinessPlanRequest, request_id)
    if r is None or r.status != "pending":
        raise NotFound("plan request not found")
    r.status = "rejected"
    for uid in _owners(db, r.org_id):
        notify(db, uid, "business.plan_rejected", "Your plan request was not approved", reason[:300],
               {"request_id": r.id})
    db.flush()
    return r


def set_plan(db: Session, org: BusinessOrg, plan: str, cycle: str | None = None) -> BusinessOrg:
    if plan not in P.PLANS or org.kind not in P.plan(plan)["kinds"]:
        raise BadRequest("that plan is not available for this kind of organisation")
    pending = _pending(db, org.id)
    match = next((r for r in pending if r.plan == plan), None)
    asked = cycle is not None or match is not None
    cycle = cycle or (match.billing_cycle if match else org.plan_cycle if org.plan == plan and org.plan_cycle else "monthly")
    if cycle not in CYCLES:
        raise BadRequest("cycle must be monthly or annual")
    now = utcnow()
    if plan in P.PAID_PLANS:
        until = aware(org.plan_until)
        renewing = org.plan == plan and until is not None and until > now
        # Setting the same running plan again without a cycle or a request (e.g. turning another request down)
        # changes nothing about the term.
        if asked or not renewing:
            org.plan_until, org.plan_cycle = add_months(until if renewing else now, CYCLES[cycle]), cycle
    else:
        org.plan_until, org.plan_cycle = None, ""
    org.plan = plan
    for r in pending:
        r.status = "approved" if r.plan == plan else "rejected"
    for uid in _owners(db, org.id):
        notify(db, uid, "business.plan_set", f"{org.name} is now on {P.plan(plan)['label']}", "", {"org": org.slug})
    db.flush()
    return org


def lapse_expired(db: Session, now: datetime | None = None) -> int:
    """Daily job: move ended paid plans back to the free base plan and tell the owner."""
    now = now or utcnow()
    n = 0
    for org in db.scalars(select(BusinessOrg).where(BusinessOrg.plan_until.is_not(None))).all():
        if aware(org.plan_until) <= now:
            org.plan, org.plan_until, org.plan_cycle = P.DEFAULT_PLAN[org.kind], None, ""
            for uid in _owners(db, org.id):
                notify(db, uid, "business.plan_ended", f"The paid plan of {org.name} ended",
                       "Briefs above the free limit are hidden until you renew or close some.", {"org": org.slug})
            n += 1
    db.flush()
    return n


def staff_plan_requests(db: Session, limit: int = 100) -> list[dict[str, Any]]:
    rows = db.execute(select(BusinessPlanRequest, BusinessOrg)
                      .join(BusinessOrg, BusinessOrg.id == BusinessPlanRequest.org_id)
                      .where(BusinessPlanRequest.status == "pending")
                      .order_by(BusinessPlanRequest.created_at).limit(limit))
    return [{**request_view(r), "slug": o.slug, "name": o.name, "current_plan": effective_plan(o),
             "requested_by": r.requested_by} for r, o in rows.all()]
