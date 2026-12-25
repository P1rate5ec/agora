"""Briefs: what an organisation is looking for. Post, edit, close, reopen, delete."""
from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.events import publish

from . import plans as P
from .billing import limits
from .models import BusinessBrief, BusinessInterest, BusinessOrg
from .safety import check_text, lock_org, one_line


def _open(db: Session, org_id: str) -> list[BusinessBrief]:
    return list(db.scalars(select(BusinessBrief).where(BusinessBrief.org_id == org_id, BusinessBrief.status == "open")
                           .order_by(BusinessBrief.created_at, BusinessBrief.id)).all())


def shown_briefs(db: Session, org: BusinessOrg) -> list[BusinessBrief]:
    """Open briefs members can see, newest first. After a downgrade only the oldest ones the plan covers stay up."""
    return list(reversed(_open(db, org.id)[: limits(org)["open_briefs"]]))


def open_count(db: Session, org_id: str) -> int:
    return len(_open(db, org_id))


def brief_view(b: BusinessBrief) -> dict[str, Any]:
    return {"id": b.id, "org_id": b.org_id, "category": b.category, "title": b.title, "body": b.body,
            "fields": b.fields, "compensation": b.compensation, "remote": b.remote, "status": b.status,
            "created_at": b.created_at.isoformat() if b.created_at else None}


def clean(data: dict[str, Any]) -> dict[str, Any]:
    """Validate the given brief fields only (None = leave as it is)."""
    out = {k: v for k, v in data.items() if v is not None}
    if "category" in out and out["category"] not in P.CATEGORIES:
        raise BadRequest("unknown category")
    for key in ("title", "compensation"):
        if key in out:
            out[key] = one_line(out[key], key)
    if "title" in out and len(out["title"]) < 4:
        raise BadRequest("give the brief a title")
    if "fields" in out:
        out["fields"] = list(dict.fromkeys(f.strip()[:60] for f in out["fields"] if f.strip()))[:12]
    check_text(out.get("title", ""), out.get("body", ""), out.get("compensation", ""))
    return out


def _room(db: Session, org: BusinessOrg) -> None:
    limit = limits(org)["open_briefs"]
    if limit == 0:
        raise Conflict("this organisation needs a plan before it can post briefs")
    if open_count(db, org.id) >= limit:
        raise Conflict("open brief limit for this plan reached; close one or change plan")


def create(db: Session, org: BusinessOrg, user_id: str, data: dict[str, Any]) -> BusinessBrief:
    data = clean(data)
    org = lock_org(db, org.id) or org
    _room(db, org)
    b = BusinessBrief(org_id=org.id, created_by=user_id, **data)
    db.add(b)
    db.flush()
    publish(db, "business.brief_opened", {"brief_id": b.id, "org_id": org.id, "category": b.category})
    return b


def edit(db: Session, b: BusinessBrief, data: dict[str, Any]) -> BusinessBrief:
    for key, value in clean(data).items():
        setattr(b, key, value)
    db.flush()
    return b


def close(db: Session, b: BusinessBrief) -> BusinessBrief:
    b.status = "closed"
    db.flush()
    return b


def reopen(db: Session, org: BusinessOrg, b: BusinessBrief) -> BusinessBrief:
    if org.status != "active":
        raise NotFound("organisation not found")
    org = lock_org(db, org.id) or org
    db.refresh(b)
    if b.status == "open":
        return b
    _room(db, org)
    b.status = "open"
    db.flush()
    return b


def remove(db: Session, b: BusinessBrief) -> None:
    db.execute(delete(BusinessInterest).where(BusinessInterest.brief_id == b.id))
    db.delete(b)
    db.flush()


def org_briefs(db: Session, org: BusinessOrg, viewer_id: str) -> list[dict[str, Any]]:
    """For seat holders: every brief, with how many hands are waiting and whether members can see it. The count is of
    the hands this viewer can open, so it never hints at somebody hidden from them."""
    from .outreach import visible_hand  # outreach.py builds on this module

    shown = {b.id for b in shown_briefs(db, org)}
    waiting = db.scalars(select(BusinessInterest).where(BusinessInterest.org_id == org.id,
                                                        BusinessInterest.status == "pending"))
    hands = Counter(h.brief_id for h in waiting if visible_hand(db, h, viewer_id))
    rows = db.scalars(select(BusinessBrief).where(BusinessBrief.org_id == org.id)
                      .order_by(BusinessBrief.created_at.desc()))
    return [{**brief_view(b), "pending_hands": hands[b.id],
             "on_hold": b.status == "open" and b.id not in shown} for b in rows]
