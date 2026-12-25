"""Two-Way References: labs, and the claims "I worked there" (README: threat model). Anything a caller may not see
answers 404 "not found", whether it exists or not."""
from __future__ import annotations

import os
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.jobs import each_item

from . import evidence, orcid, pool
from .models import Affiliation, Lab
from .timing import aware

NOT_FOUND = "not found"
DAY = 86400
RECHECK_AFTER = timedelta(days=30)
PAGE = 50
_DOMAIN = re.compile(r"^(?=.{4,200}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
PUBLIC_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "me.com",
               "proton.me", "protonmail.com", "aol.com", "gmx.com", "gmx.net", "qq.com", "163.com", "126.com", "mail.ru",
               "yandex.ru", "yandex.com", "zoho.com", "fastmail.com"}


def flag_enabled() -> bool:
    return os.environ.get("AGORA_FLAG_LABREFS", "0") == "1"


def free_text_enabled() -> bool:
    """Written messages are a second, separate switch: ready-made questions come first, free text needs legal review."""
    return flag_enabled() and os.environ.get("AGORA_LABREFS_FREE_TEXT", "0") == "1"


def rate_ok(db: Session, user_id: str, action: str, limit: int, per: int = DAY) -> bool:
    """Counts the attempt. Also holds a lock per member and action until the request ends, so two identical requests
    at once run one after the other."""
    from agora.modules.moderation import api as mod

    return mod.allow_action(db, user_id, f"labrefs.{action}", limit, per)


def check_text(value: str, what: str) -> None:
    from agora.modules.moderation import api as mod

    ok, _reasons = mod.check_text(value)
    if not ok:
        raise BadRequest(f"{what} was not accepted by the content filter; please rephrase")


# ---------------------------------------------------------------- labs
def lab_view(lab: Lab) -> dict[str, Any]:
    return {"id": lab.id, "name": lab.name, "institution": lab.institution, "institution_domain": lab.institution_domain,
            "open_for_questions": lab.pool_open and not lab.hidden}


def create_lab(db: Session, user_id: str, name: str, pi_orcid: str, institution_domain: str, institution: str = "") -> Lab:
    """One page per lab head: adding a lab that exists gives back the existing page."""
    name, institution = " ".join(name.split()), " ".join(institution.split())
    head, domain = orcid.normalise(pi_orcid), institution_domain.strip().lower().rstrip(".")
    if len(name) < 2 or not evidence.is_a_name(name):
        raise BadRequest("Please give the lab's own name, like Rivera Lab.")
    if not head:
        raise BadRequest("That does not look like an ORCID iD. It has 16 digits, like 0000-0002-1825-0097.")
    if domain and (not _DOMAIN.match(domain) or domain in PUBLIC_MAIL):
        raise BadRequest("Please give the institution's own web domain, like university.edu.")
    check_text(f"{name}\n{institution}", "The name")
    if not rate_ok(db, user_id, "lab", 5):
        raise BadRequest("You have added several labs today. Please try again tomorrow.")
    if db.get_bind().dialect.name == "postgresql":  # two people adding the same lab at once
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"labrefs.lab:{head}"})
    lab = db.execute(select(Lab).where(Lab.pi_orcid == head).order_by(Lab.created_at, Lab.id).limit(1)).scalar_one_or_none()
    if lab is None:
        lab = Lab(name=name, institution=institution, pi_orcid=head, institution_domain=domain, created_by=user_id)
        db.add(lab)
        db.flush()
    elif lab.hidden:
        raise BadRequest("This lab cannot be added.")
    return lab


def list_labs(db: Session, q: str = "", limit: int = PAGE, offset: int = 0) -> list[Lab]:
    stmt = select(Lab).where(Lab.hidden.is_(False)).order_by(Lab.name, Lab.id).limit(limit).offset(offset)
    if q.strip():
        like = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip()) + "%"
        stmt = stmt.where(Lab.name.ilike(like, escape="\\") | Lab.institution.ilike(like, escape="\\"))
    return list(db.execute(stmt).scalars())


def get_lab(db: Session, lab_id: str) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None or lab.hidden:
        raise NotFound(NOT_FOUND)
    return lab


# ---------------------------------------------------------------- "I worked there"
def claim_affiliation(db: Session, user_id: str, lab_id: str, status: str, kind: str,
                      open_to_questions: bool | None = None) -> Affiliation | None:
    """None when it could not be verified: one answer for every reason, and the attempt still counts."""
    lab = get_lab(db, lab_id)
    if status not in ("former", "current") or kind not in evidence.EVIDENCE:
        raise BadRequest("Please choose former or current, and how Agora can check it.")
    if not rate_ok(db, user_id, "claim", 10):
        raise BadRequest("You have tried this several times today. Please try again tomorrow.")
    user = db.get(User, user_id)
    if user is None or evidence.own_orcid(db, user_id) == lab.pi_orcid or not evidence.holds(db, user_id, lab, kind):
        return None
    aff = db.execute(select(Affiliation).where(Affiliation.lab_id == lab_id, Affiliation.user_id == user_id)
                     .limit(1)).scalar_one_or_none()
    if aff is None:  # current members are asked only if they say so
        aff = Affiliation(lab_id=lab_id, user_id=user_id, open_to_questions=status == "former")
        db.add(aff)
    elif status == "current" and aff.status != "current":
        aff.open_to_questions = False
    if open_to_questions is not None:
        aff.open_to_questions = open_to_questions
    aff.status, aff.evidence, aff.verified_at = status, kind, utcnow()
    db.flush()
    return aff


def my_affiliations(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(Affiliation, Lab).join(Lab, Lab.id == Affiliation.lab_id).where(Affiliation.user_id == user_id)
                      .order_by(Affiliation.created_at.desc())).all()
    return [aff_view(a, lab) for a, lab in rows]


def _my_affiliation(db: Session, user_id: str, aff_id: str) -> Affiliation:
    aff = db.get(Affiliation, aff_id)
    if aff is None or aff.user_id != user_id:
        raise NotFound(NOT_FOUND)
    return aff


def set_open(db: Session, user_id: str, aff_id: str, open_: bool) -> dict[str, Any]:
    aff = _my_affiliation(db, user_id, aff_id)
    aff.open_to_questions = open_
    db.flush()
    return aff_view(aff, db.get(Lab, aff.lab_id))


def remove_affiliation(db: Session, user_id: str, aff_id: str) -> None:
    """Stops new questions. Conversations the member is in go on until they end them."""
    db.delete(_my_affiliation(db, user_id, aff_id))
    db.flush()


def aff_view(a: Affiliation, lab: Lab | None) -> dict[str, Any]:
    return {"id": a.id, "lab_id": a.lab_id, "lab_name": lab.name if lab else "", "status": a.status, "evidence": a.evidence,
            "open_to_questions": a.open_to_questions, "verified": a.verified_at is not None}


# ---------------------------------------------------------------- job parts
def recheck_evidence(db: Session, limit: int = 200) -> int:
    """Evidence can stop holding (a paper is disowned, an ORCID sign-in removed): look again every month."""
    now, n = utcnow(), 0
    ids = db.execute(select(Affiliation.id).where(Affiliation.verified_at.is_not(None), Affiliation.verified_at < now - RECHECK_AFTER)
                     .order_by(Affiliation.verified_at).limit(limit)).scalars().all()
    for aff_id in ids:
        with each_item(db, "labrefs evidence"):
            aff = db.get(Affiliation, aff_id)
            lab = db.get(Lab, aff.lab_id) if aff else None
            if aff is None or lab is None:
                continue
            aff.verified_at = now if evidence.holds(db, aff.user_id, lab, aff.evidence) else None  # ORCID down: raises, retried
            n += 1
    return n


def publish_pools(db: Session, limit: int = 500) -> int:
    now, n = utcnow(), 0
    due = (Lab.pool_checked_at.is_(None)) | (Lab.pool_checked_at < now - pool.PUBLISH_EVERY)
    for lab_id in db.execute(select(Lab.id).where(due).order_by(Lab.id).limit(limit)).scalars().all():
        with each_item(db, "labrefs pool"):
            lab = db.get(Lab, lab_id)
            if lab is not None:
                pool.publish(db, lab, now)
                n += 1
    return n


def days_since(dt: Any) -> int:
    return (utcnow() - aware(dt)).days
