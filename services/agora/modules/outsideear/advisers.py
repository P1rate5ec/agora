"""People who volunteer to advise: who may, how Agora knows they are senior, and how much they take on."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.ids import utcnow

from .models import Adviser, Bar, Conversation, Offer

NOT_FOUND = "not found"
SENIOR_STAGES = {"faculty", "industry", "senior", "emeritus", "staff_scientist"}
RECORD_YEARS = 10  # a publication record this long, on a verified identity, counts as senior
RECORD_WORKS = 10
MAX_WAITING_OFFERS = 3  # questions one adviser may hold unread at a time
BASIS_TEXT = {"career": "Career checked by Agora staff", "record": "Ten or more years of publications on a verified ORCID iD",
              "self": "Says they are senior; not checked by Agora"}


def persona(db: Session, user_id: str) -> dict[str, Any] | None:
    from agora.modules.profile import api as profile_api

    p = profile_api.persona_for(db, user_id)
    return {"pen_name": p.get("pen_name", ""), "badges": list(p.get("badges") or [])} if p else None


def require_persona(db: Session, user_id: str) -> dict[str, Any]:
    p = persona(db, user_id)
    if p is None:
        raise BadRequest("set and enable a pen name in your profile first")
    return p


def check_not_barred(db: Session, user_id: str) -> None:
    if db.execute(select(Bar.id).where(Bar.user_id == user_id)).first() is not None:
        raise Forbidden("Outside Ear is not available to you right now. Contact support if you think this is a mistake.")


def is_senior(db: Session, user_id: str) -> bool:
    """The member SAYS they are senior (profile career stage). See `seniority` for what Agora can confirm."""
    from agora.modules.profile import api as profile_api

    return ((profile_api.get_profile(db, user_id) or {}).get("career_stage") or "") in SENIOR_STAGES


def seniority(db: Session, user_id: str) -> str:
    """career (staff checked it) | record (long publication record on a verified identity) | self (only their word) | none."""
    if not is_senior(db, user_id):
        return "none"
    from agora.modules.integrations import api as integ
    from agora.modules.profile import api as profile_api

    if ((profile_api.export_user_data(db, user_id) or {}).get("persona") or {}).get("career_verified"):
        return "career"
    # Only OpenAlex records count: anyone can add works to their own ORCID record by hand.
    years = [w["year"] for w in integ.works_for(db, user_id)
             if w.get("year") and w.get("unverified") is False and w.get("source") == "openalex"]
    if len(years) >= RECORD_WORKS and min(years) <= utcnow().year - RECORD_YEARS:
        return "record"
    return "self"


def mine(db: Session, user_id: str) -> Adviser | None:
    return db.execute(select(Adviser).where(Adviser.user_id == user_id)).scalar_one_or_none()


def volunteer(db: Session, user_id: str, topics: list[str], capacity: int, active: bool) -> Adviser:
    check_not_barred(db, user_id)
    if not is_senior(db, user_id):
        raise BadRequest("advisers must be senior researchers (career stage faculty, industry or staff scientist)")
    require_persona(db, user_id)
    topics = [t.strip()[:80] for t in topics if t.strip()][:20]
    if not topics or not 1 <= capacity <= 20:
        raise BadRequest("give at least one topic and a monthly capacity of 1 to 20")
    adv = mine(db, user_id)
    if adv is None:
        adv = Adviser(user_id=user_id)
        db.add(adv)
    adv.topics, adv.monthly_capacity, adv.active = topics, capacity, active
    db.flush()
    if not active:
        drop_offers(db, user_id)
    return adv


def leave(db: Session, user_id: str) -> None:
    """Stop advising: waiting questions go to someone else; conversations already open stay open."""
    adv = mine(db, user_id)
    if adv is None:
        raise NotFound(NOT_FOUND)
    drop_offers(db, user_id)
    db.delete(adv)
    db.flush()


def drop_offers(db: Session, user_id: str) -> None:
    from . import service
    from .models import EarRequest

    rows = db.execute(select(Offer).where(Offer.adviser_id == user_id, Offer.status == "pending")).scalars().all()
    for off in rows:
        off.status = "withdrawn"
    db.flush()
    for off in rows:
        req = db.get(EarRequest, off.request_id)
        if req is not None:
            service.offer_next(db, req)


def month() -> str:
    return utcnow().strftime("%Y-%m")


def used_this_month(db: Session, adv: Adviser) -> int:
    rows = db.execute(select(func.count()).select_from(Conversation).where(
        Conversation.adviser_id == adv.user_id, Conversation.month == month())).scalar_one()
    return max(int(rows), adv.used_count if adv.used_month == month() else 0)


def has_capacity(db: Session, adv: Adviser) -> bool:
    return adv.active and used_this_month(db, adv) < adv.monthly_capacity


def may_take_offer(db: Session, adv: Adviser) -> bool:
    waiting = db.execute(select(func.count()).select_from(Offer).where(
        Offer.adviser_id == adv.user_id, Offer.status == "pending")).scalar_one()
    return has_capacity(db, adv) and waiting < MAX_WAITING_OFFERS


def count_one(db: Session, adv: Adviser) -> None:
    used = used_this_month(db, adv)
    adv.used_month, adv.used_count = month(), used + 1


def view(db: Session, a: Adviser) -> dict[str, Any]:
    basis = seniority(db, a.user_id)
    return {"topics": a.topics, "monthly_capacity": a.monthly_capacity, "active": a.active,
            "used_this_month": used_this_month(db, a), "verified": basis in ("career", "record"),
            "basis": BASIS_TEXT.get(basis, "Your profile no longer shows a senior career stage")}
