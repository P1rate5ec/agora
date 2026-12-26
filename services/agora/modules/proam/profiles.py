"""Amateur profiles: skills, equipment, a coarse region, and the record of accepted work."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound

from . import common, rules
from .location import region_problem
from .models import PACredit, PAProfile


def upsert_profile(db: Session, user_id: str, data: dict) -> PAProfile:
    if p := region_problem(data.get("region", "")):
        raise BadRequest(p)
    for e in data.get("equipment", []):
        if e.get("kind") not in rules.EQUIPMENT_KINDS:
            raise BadRequest(f"equipment kind must be one of {rules.EQUIPMENT_KINDS}")
    texts = [data.get("bio", ""), *data.get("skills", []), *[e.get("detail", "") for e in data.get("equipment", [])]]
    rules.clean_text(*texts)
    rules.coarse_text(*texts)
    prof = profile_of(db, user_id) or PAProfile(user_id=user_id)
    for k, v in data.items():
        setattr(prof, k, v)
    db.add(prof)
    db.flush()
    return prof


def profile_of(db: Session, user_id: str) -> PAProfile | None:
    return db.execute(select(PAProfile).where(PAProfile.user_id == user_id)).scalar_one_or_none()


def visible_profile(db: Session, user_id: str, viewer_id: str) -> dict:
    prof = profile_of(db, user_id)
    mine = user_id == viewer_id
    if prof is None or (not mine and (not prof.visible or not common.may_reach(db, viewer_id, user_id))):
        raise NotFound("no profile")
    return profile_view(db, prof, mine=mine)


def own_note(c: PACredit) -> str:
    """The note as the helper reads it. Why an Assist was refused is worded for the researcher ("you already...")."""
    if c.credit_type == "assists" and not c.ledger_logged:
        return "Your Assist has not been sent yet. The researcher can try again later."
    return c.note


def profile_view(db: Session, prof: PAProfile, mine: bool = True) -> dict:
    """Others see the record of accepted work; notes and unanswered submissions are the owner's own business."""
    d = {"user_id": prof.user_id, "skills": prof.skills, "equipment": prof.equipment, "region": prof.region,
         "bio": prof.bio, "tier": prof.tier, "accepted_count": prof.accepted_count}
    q = select(PACredit).where(PACredit.user_id == prof.user_id)
    if not mine:
        q = q.where(PACredit.credit_type != "unreviewed")
    d["record"] = [{"title": c.title, "credit_type": c.credit_type, "at": c.created_at.isoformat(),
                    **({"note": own_note(c), "ledger_logged": c.ledger_logged} if mine else {})}
                   for c in db.execute(q.order_by(PACredit.created_at.desc()).limit(50)).scalars()]
    if mine:
        d["visible"] = prof.visible
    return d
