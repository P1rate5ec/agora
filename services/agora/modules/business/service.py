"""Organisation pages, the startup directory and the staff queue."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.events import publish

from . import billing, briefs
from . import plans as P
from .models import (
    BusinessBrief,
    BusinessInterest,
    BusinessIntro,
    BusinessOrg,
    BusinessPlanRequest,
    BusinessSeat,
)
from .safety import check_name, check_text, clean_website, lock_user, one_line

ADMIN_ROLES = ("owner", "admin")
MAX_OWNED = 3
_RESERVED_SLUGS = {"join", "new", "admin"}


def _slugify(db: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "org"
    slug, n = base, 1
    while slug in _RESERVED_SLUGS or db.scalar(select(BusinessOrg.id).where(BusinessOrg.slug == slug)):
        n += 1
        slug = f"{base}-{n}"
    return slug


def clean_list(values: list[str] | None, allowed: tuple[str, ...] | None = None, limit: int = 12) -> list[str]:
    out: list[str] = []
    for v in values or []:
        v = str(v).strip()[:60]
        if not v or v in out:
            continue
        if allowed is not None and v not in allowed:
            raise BadRequest(f"unknown value: {v}")
        out.append(v)
    return out[:limit]


# ---------- lookups ----------

def get_org(db: Session, org_id_or_slug: str, *, active_only: bool = True) -> BusinessOrg:
    org = db.get(BusinessOrg, org_id_or_slug) or db.scalar(select(BusinessOrg).where(BusinessOrg.slug == org_id_or_slug))
    if org is None or (active_only and org.status != "active"):
        raise NotFound("organisation not found")
    return org


def seat_of(db: Session, org_id: str, user_id: str) -> BusinessSeat | None:
    return db.scalar(select(BusinessSeat).where(BusinessSeat.org_id == org_id, BusinessSeat.user_id == user_id,
                                                BusinessSeat.accepted.is_(True)))


def require_seat(db: Session, org_id: str, user_id: str, admin: bool = False) -> BusinessSeat:
    seat = seat_of(db, org_id, user_id)
    if seat is None or (admin and seat.role not in ADMIN_ROLES):
        raise Forbidden("you do not hold a seat with that role in this organisation")
    return seat


def seat_org(db: Session, slug: str, user_id: str, *, admin: bool = False, active: bool = True) -> BusinessOrg:
    """The organisation, for someone who holds a seat there."""
    org = get_org(db, slug, active_only=False)
    if org.status != "active" and seat_of(db, org.id, user_id) is None:
        raise NotFound("organisation not found")
    require_seat(db, org.id, user_id, admin=admin)
    if active and org.status != "active":
        raise Conflict("this organisation is suspended; contact Agora support")
    return org


# ---------- create / edit ----------

def create_org(db: Session, user_id: str, data: dict[str, Any]) -> BusinessOrg:
    kind = data.get("kind", "startup")
    if kind not in P.KINDS:
        raise BadRequest("kind must be startup or business")
    if data.get("stage", "idea") not in P.STAGES:
        raise BadRequest("unknown stage")
    lock_user(db, user_id)
    owned = db.scalar(select(func.count()).select_from(BusinessSeat).where(
        BusinessSeat.user_id == user_id, BusinessSeat.role == "owner"))
    if owned >= MAX_OWNED:
        raise Conflict("you already own 3 organisations")
    name = check_name(db, data["name"], user_id)
    check_text(name, data.get("tagline", ""), data.get("about", ""), data.get("location", ""),
               *(data.get("fields") or []))
    org = BusinessOrg(
        slug=_slugify(db, name), name=name, kind=kind, tagline=one_line(data.get("tagline", ""), "the tagline"),
        about=data.get("about", ""), website=clean_website(data.get("website", "")),
        location=one_line(data.get("location", ""), "the location"),
        fields=clean_list(data.get("fields")), stage=data.get("stage", "idea"), team_size=data.get("team_size", 1),
        founded_year=data.get("founded_year"), looking_for=clean_list(data.get("looking_for"), P.CATEGORIES),
        plan=P.DEFAULT_PLAN[kind], created_by=user_id,
    )
    db.add(org)
    db.flush()
    db.add(BusinessSeat(org_id=org.id, user_id=user_id, role="owner", accepted=True))
    db.flush()
    publish(db, "business.org_created", {"org_id": org.id, "kind": kind})
    return org


EDITABLE = ("name", "tagline", "about", "website", "location", "fields", "stage", "team_size", "founded_year",
            "looking_for")


def update_org(db: Session, slug: str, user_id: str, data: dict[str, Any]) -> BusinessOrg:
    """A new name or website needs verifying again, so the badge cannot be carried to another identity."""
    org = seat_org(db, slug, user_id, admin=True)
    check_text(data.get("name") or "", data.get("tagline") or "", data.get("about") or "",
               data.get("location") or "", *(data.get("fields") or []))
    before = (org.name, org.website)
    for key in EDITABLE:
        val = data.get(key)
        if val is None:
            continue
        if key == "name":
            val = check_name(db, val, user_id, org.id)
        elif key == "website":
            val = clean_website(val)
        elif key in ("tagline", "location"):
            val = one_line(val, f"the {key}")
        elif key == "fields":
            val = clean_list(val)
        elif key == "looking_for":
            val = clean_list(val, P.CATEGORIES)
        elif key == "stage" and val not in P.STAGES:
            raise BadRequest("unknown stage")
        setattr(org, key, val)
    if (org.name, org.website) != before:
        org.verified = False
    db.flush()
    return org


def delete_org(db: Session, slug: str, user_id: str) -> None:
    """The owner closes the organisation: page, seats, briefs, hands and intros are erased."""
    org = seat_org(db, slug, user_id, active=False)
    if require_seat(db, org.id, user_id).role != "owner":
        raise Forbidden("only the owner can close the organisation")
    if org.status != "active":
        raise Conflict("this organisation is suspended; contact Agora support")
    for model in (BusinessInterest, BusinessIntro, BusinessBrief, BusinessPlanRequest, BusinessSeat):
        db.execute(delete(model).where(model.org_id == org.id))
    db.delete(org)
    db.flush()


def org_view(db: Session, org: BusinessOrg, viewer_id: str | None = None) -> dict[str, Any]:
    """Public page data. Never lists who holds seats."""
    p = billing.limits(org)
    out: dict[str, Any] = {
        "id": org.id, "slug": org.slug, "name": org.name, "kind": org.kind, "tagline": org.tagline, "about": org.about,
        "website": org.website, "location": org.location, "fields": org.fields, "stage": org.stage,
        "team_size": org.team_size, "founded_year": org.founded_year, "looking_for": org.looking_for,
        "verified": billing.verified_badge(org), "plan_label": p["label"],
        "open_briefs": [briefs.brief_view(b) for b in briefs.shown_briefs(db, org)],
    }
    if viewer_id is not None:
        seat = seat_of(db, org.id, viewer_id)
        out["my_role"] = seat.role if seat else None
        if seat:
            out["status"] = org.status
    return out


def view_for(db: Session, slug: str, viewer_id: str) -> dict[str, Any]:
    org = get_org(db, slug, active_only=False)
    if org.status != "active" and seat_of(db, org.id, viewer_id) is None:
        raise NotFound("organisation not found")
    return org_view(db, org, viewer_id)


def directory(db: Session, kind: str | None = None, field: str | None = None, looking_for: str | None = None,
              q: str | None = None, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    stmt = select(BusinessOrg).where(BusinessOrg.status == "active").order_by(
        BusinessOrg.verified.desc(), BusinessOrg.created_at.desc(), BusinessOrg.id)
    if kind:
        stmt = stmt.where(BusinessOrg.kind == kind)
    out: list[dict[str, Any]] = []
    skipped = 0
    for org in db.scalars(stmt).all():
        if field and not any(field.lower() in f.lower() for f in org.fields):
            continue
        if looking_for and looking_for not in org.looking_for:
            continue
        if q and q.lower() not in f"{org.name} {org.tagline} {' '.join(org.fields)}".lower():
            continue
        if skipped < offset:
            skipped += 1
            continue
        out.append({"slug": org.slug, "name": org.name, "kind": org.kind, "tagline": org.tagline, "fields": org.fields,
                    "stage": org.stage, "looking_for": org.looking_for, "location": org.location,
                    "verified": billing.verified_badge(org), "open_briefs": len(briefs.shown_briefs(db, org))})
        if len(out) >= limit:
            break
    return out


def my_orgs(db: Session, user_id: str) -> list[dict[str, Any]]:
    seats = db.scalars(select(BusinessSeat).where(BusinessSeat.user_id == user_id)).all()
    out = []
    for s in seats:
        org = db.get(BusinessOrg, s.org_id)
        if org is not None:
            out.append({"seat_id": s.id, "role": s.role, "accepted": s.accepted, "slug": org.slug, "name": org.name,
                        "kind": org.kind, "plan": billing.effective_plan(org), "status": org.status})
    return out


# ---------- staff ----------

def set_status(db: Session, org_id: str, *, verified: bool | None = None, status: str | None = None) -> BusinessOrg:
    org = get_org(db, org_id, active_only=False)
    if verified is not None:
        org.verified = verified
    if status is not None:
        if status not in ("active", "suspended"):
            raise BadRequest("status must be active or suspended")
        org.status = status
    db.flush()
    return org


def staff_orgs(db: Session, show: str, limit: int = 100) -> list[dict[str, Any]]:
    q = select(BusinessOrg).order_by(BusinessOrg.created_at.desc()).limit(limit)
    if show == "unverified":
        q = q.where(BusinessOrg.verified.is_(False), BusinessOrg.status == "active")
    elif show == "suspended":
        q = q.where(BusinessOrg.status == "suspended")
    return [{"slug": o.slug, "name": o.name, "kind": o.kind, "tagline": o.tagline, "website": o.website,
             "plan": billing.effective_plan(o), "verified": o.verified, "status": o.status, "created_by": o.created_by,
             "created_at": o.created_at.isoformat() if o.created_at else None} for o in db.scalars(q)]
