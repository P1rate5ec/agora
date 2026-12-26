"""Functions other modules may call, plus periodic jobs."""
from __future__ import annotations

from functools import partial
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from agora.core import release

from . import billing
from . import plans as P
from . import service as S
from .models import (
    BusinessBrief,
    BusinessInterest,
    BusinessIntro,
    BusinessOptIn,
    BusinessOrg,
    BusinessPlanRequest,
    BusinessSeat,
)


def orgs_of(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Organisations where the user holds an accepted seat: [{slug, name, kind, role}]."""
    return [{k: o[k] for k in ("slug", "name", "kind", "role")} for o in S.my_orgs(db, user_id) if o["accepted"]]


def is_business_seat(db: Session, user_id: str) -> bool:
    return bool(orgs_of(db, user_id))


def _plan_of(db: Session, user_id: str) -> str:
    if not release.is_running("business"):
        return "individual"
    for o in S.my_orgs(db, user_id):
        if o["accepted"] and o["status"] == "active" and o["plan"] in P.PAID_PLANS:
            return "business"
    return "individual"


# plan_of(db, user_id) -> "business" | "individual" (the keys of byoagent's plan table): "business" when the user
# holds an accepted seat in an active organisation whose paid plan is in force. A partial on purpose: unlike other
# api functions it must answer "individual", not refuse, while this module is switched off.
plan_of = partial(_plan_of)


def accepts_intros(db: Session, user_id: str, category: str) -> bool:
    """For the member's own UI only. Never expose this to organisations."""
    row = db.scalar(select(BusinessOptIn).where(BusinessOptIn.user_id == user_id))
    return bool(row and not row.paused and category in row.categories)


def lapse_expired(db: Session) -> int:
    return billing.lapse_expired(db)


PERIODIC_JOBS = [("business.lapse_expired", lapse_expired, 86400)]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    from . import outreach as O
    sent = db.scalars(select(BusinessIntro).where(BusinessIntro.sender_id == user_id, BusinessIntro.status != "refused"))
    posted = db.scalars(select(BusinessBrief).where(BusinessBrief.created_by == user_id))
    return {"orgs": S.my_orgs(db, user_id), **O.my_activity(db, user_id),
            "intros_sent": [{"category": i.category, "message": i.message} for i in sent],
            "briefs_posted": [{"title": b.title, "body": b.body, "status": b.status} for b in posted]}


def erase_user(db: Session, user_id: str) -> None:
    """Called on user.deleted: drop consent, hands and seats; unlink intros; hand ownership to an admin, or suspend."""
    db.execute(delete(BusinessOptIn).where(BusinessOptIn.user_id == user_id))
    db.execute(delete(BusinessInterest).where(BusinessInterest.user_id == user_id))
    # Intros stay as anonymous rows: removing them would let the sender see which requests were to one person.
    for i in db.scalars(select(BusinessIntro).where(BusinessIntro.user_id == user_id)):
        i.user_id, i.hand_id, i.conversation_id = "", "", None
        i.status = "accepted" if i.status == "accepted" else "suppressed"
    for i in db.scalars(select(BusinessIntro).where(BusinessIntro.sender_id == user_id)):
        i.sender_id = ""
    for b in db.scalars(select(BusinessBrief).where(BusinessBrief.created_by == user_id)):
        b.created_by = ""
    for r in db.scalars(select(BusinessPlanRequest).where(BusinessPlanRequest.requested_by == user_id)):
        r.requested_by = ""
    for h in db.scalars(select(BusinessInterest).where(BusinessInterest.answered_by == user_id)):
        h.answered_by = ""
    db.execute(update(BusinessOrg).where(BusinessOrg.created_by == user_id).values(created_by=""))
    owned = [s.org_id for s in db.scalars(select(BusinessSeat).where(BusinessSeat.user_id == user_id,
                                                                    BusinessSeat.role == "owner"))]
    db.execute(delete(BusinessSeat).where(BusinessSeat.user_id == user_id))
    for org_id in owned:
        org = db.get(BusinessOrg, org_id)
        if org is None:
            continue
        heir = db.scalar(select(BusinessSeat).where(
            BusinessSeat.org_id == org_id, BusinessSeat.role == "admin", BusinessSeat.accepted.is_(True))
            .order_by(BusinessSeat.created_at))
        if heir is not None:
            heir.role = "owner"
        else:
            org.status = "suspended"
    db.flush()
