"""The member's side and raised hands, with the member always in control.

1. Members browse briefs (ranked on THEIR side by their own fields; the org never learns who looked).
2. A member raises a hand on a brief. The org sees the pen name, badges and the member's note.
3. Intro requests are in intros.py. Contact details are never shared. On accept, a direct chat opens.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.bridge import get_chat_bridge
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.events import publish
from agora.core.models import User
from agora.core.notify import notify

from . import billing, briefs
from . import plans as P
from . import service as S
from .models import BusinessBrief, BusinessInterest, BusinessIntro, BusinessOptIn, BusinessOrg, BusinessSeat
from .safety import allow, blocked, check_text

HANDS_PER_DAY = 20


def persona(db: Session, user_id: str) -> dict[str, Any]:
    """Pen name and badges only. Falls back to a neutral label, never the real name."""
    try:
        from agora.modules.profile import api as profile_api
        p = profile_api.persona_for(db, user_id) or {}
    except Exception:  # noqa: BLE001 - profile module missing
        p = {}
    return {"pen_name": p.get("pen_name") or "Agora member", "badges": list(p.get("badges") or [])}


def _member_fields(db: Session, user_id: str) -> set[str]:
    try:
        from agora.modules.matching import api as matching_api
        fields = set(matching_api.fields_of(db, user_id))
        if fields:
            return {f.lower() for f in fields}
    except Exception:  # noqa: BLE001, S110 - matching missing; fall back to the profile
        pass
    try:
        from agora.modules.profile import api as profile_api
        prof = profile_api.get_profile(db, user_id) or {}
        return {str(f).lower() for f in (prof.get("fields") or []) + (prof.get("topics") or [])}
    except Exception:  # noqa: BLE001
        return set()


def open_dm(db: Session, user_ids: list[str], first: str) -> str | None:
    zids = [u.zulip_user_id for u in (db.get(User, i) for i in user_ids) if u is not None and u.zulip_user_id]
    if len(zids) < 2:
        return None
    try:
        return get_chat_bridge().open_dm(zids, first)
    except Exception:  # noqa: BLE001 - chat engine down; the accept stands and can be retried
        return None


def active_user(db: Session, user_id: str) -> bool:
    u = db.get(User, user_id) if user_id else None
    return u is not None and u.status == "active" and not u.is_agent


def seat_ids(db: Session, org_id: str) -> list[str]:
    return list(db.scalars(select(BusinessSeat.user_id).where(BusinessSeat.org_id == org_id,
                                                              BusinessSeat.accepted.is_(True))))


# ---------- member side ----------

def optin_row(db: Session, user_id: str, lock: bool = False) -> BusinessOptIn | None:
    stmt = select(BusinessOptIn).where(BusinessOptIn.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalar(stmt)


def get_optin(db: Session, user_id: str) -> dict[str, Any]:
    row = optin_row(db, user_id)
    muted = []
    for oid in (row.muted_orgs if row else None) or []:
        org = db.get(BusinessOrg, oid)
        if org is not None:
            muted.append({"slug": org.slug, "name": org.name})
    return {"categories": list(row.categories) if row else [], "paused": bool(row.paused) if row else False,
            "muted": muted}


def _ensure_optin(db: Session, user_id: str) -> BusinessOptIn:
    row = optin_row(db, user_id, lock=True)
    if row is None:
        row = BusinessOptIn(user_id=user_id, categories=[], paused=False, muted_orgs=[])
        db.add(row)
    return row


def set_optin(db: Session, user_id: str, categories: list[str], paused: bool = False) -> dict[str, Any]:
    cats = S.clean_list(categories, P.CATEGORIES)
    row = _ensure_optin(db, user_id)
    row.categories, row.paused = cats, paused
    db.flush()
    return get_optin(db, user_id)


def mute(db: Session, user_id: str, slug: str, muted: bool) -> dict[str, Any]:
    """Stop (or allow again) intro requests from one organisation. The organisation cannot tell."""
    org = S.get_org(db, slug, active_only=False)
    row = _ensure_optin(db, user_id)
    ids = [i for i in (row.muted_orgs or []) if i != org.id]
    row.muted_orgs = [*ids, org.id] if muted else ids
    if muted:
        _close_pending(db, user_id, org.id)
    db.flush()
    return get_optin(db, user_id)


def _close_pending(db: Session, user_id: str, org_id: str | None = None) -> None:
    stmt = select(BusinessIntro).where(BusinessIntro.user_id == user_id, BusinessIntro.status == "pending")
    if org_id:
        stmt = stmt.where(BusinessIntro.org_id == org_id)
    for row in db.scalars(stmt):
        row.status, row.responded_at = "declined", datetime.now(UTC)


def stop_all(db: Session, user_id: str) -> dict[str, Any]:
    """The one-tap unsubscribe shown on every intro. Waiting requests are declined too."""
    out = set_optin(db, user_id, [], paused=True)
    _close_pending(db, user_id)
    db.flush()
    return out


def briefs_for_me(db: Session, user_id: str, category: str | None = None, limit: int = 50,
                  offset: int = 0) -> list[dict[str, Any]]:
    mine = _member_fields(db, user_id)
    raised = set(db.scalars(select(BusinessInterest.brief_id).where(BusinessInterest.user_id == user_id,
                                                                    BusinessInterest.status != "withdrawn")))
    seated: set[str] = set()
    scored = []
    for org in db.scalars(select(BusinessOrg).where(BusinessOrg.status == "active")):
        if S.seat_of(db, org.id, user_id) is not None:
            seated.add(org.id)
        for b in briefs.shown_briefs(db, org):
            if category and b.category != category:
                continue
            overlap = len(mine & {f.lower() for f in b.fields})
            scored.append((overlap, b.created_at or datetime.min.replace(tzinfo=UTC), b.id, b, org))
    scored.sort(key=lambda t: t[:3], reverse=True)
    return [{**briefs.brief_view(b),
             "org": {"slug": org.slug, "name": org.name, "kind": org.kind, "verified": billing.verified_badge(org)},
             "matches_my_fields": overlap > 0, "raised": b.id in raised, "yours": org.id in seated}
            for overlap, _, _, b, org in scored[offset:offset + limit]]


def raise_hand(db: Session, brief_id: str, user_id: str, note: str) -> BusinessInterest:
    b = db.execute(select(BusinessBrief).where(BusinessBrief.id == brief_id).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    org = db.get(BusinessOrg, b.org_id) if b else None
    if b is None or org is None or org.status != "active" or b.id not in {x.id for x in briefs.shown_briefs(db, org)}:
        raise NotFound("brief not found or closed")
    if S.seat_of(db, b.org_id, user_id):
        raise BadRequest("you hold a seat in this organisation")
    row = db.scalar(select(BusinessInterest).where(BusinessInterest.brief_id == b.id,
                                                   BusinessInterest.user_id == user_id))
    if row is not None and row.status != "withdrawn":
        raise Conflict("you already raised your hand on this brief")
    check_text(note)
    allow(db, user_id, "business.raise_hand", HANDS_PER_DAY, 86400)
    first = row is None
    if row is None:
        row = BusinessInterest(brief_id=b.id, org_id=b.org_id, user_id=user_id, note=note)
        db.add(row)
    else:
        row.note, row.status, row.answered_by, row.conversation_id = note, "pending", "", None
    db.flush()
    publish(db, "business.hand_raised", {"brief_id": b.id, "org_id": b.org_id})  # no user id in the event
    if first:  # raising again after a withdrawal does not notify twice
        for uid in seat_ids(db, b.org_id):
            if blocked(db, uid, user_id):
                continue  # they cannot open it, so do not hint at it
            notify(db, uid, "business.hand_received", f"Someone raised a hand on “{b.title}”",
                   "See it on your organisation page.", {"org": org.slug, "brief_id": b.id})
    return row


def withdraw_hand(db: Session, interest_id: str, user_id: str) -> None:
    row = db.get(BusinessInterest, interest_id)
    if row is None or row.user_id != user_id:
        raise NotFound("not found")
    row.status, row.note, row.conversation_id = "withdrawn", "", None
    db.flush()


def my_activity(db: Session, user_id: str) -> dict[str, Any]:
    from .intros import received  # intros.py builds on this module

    hands = db.scalars(select(BusinessInterest).where(BusinessInterest.user_id == user_id,
                                                      BusinessInterest.status != "withdrawn")
                       .order_by(BusinessInterest.created_at.desc())).all()

    def view(h: BusinessInterest) -> dict[str, Any]:
        o, b = db.get(BusinessOrg, h.org_id), db.get(BusinessBrief, h.brief_id)
        return {"id": h.id, "brief_id": h.brief_id, "brief": b.title if b else "(removed)", "note": h.note,
                "org": o.name if o else "(removed)", "slug": o.slug if o else None, "status": h.status,
                "conversation_id": h.conversation_id}
    return {"hands": [view(h) for h in hands], "intros": received(db, user_id), "optin": get_optin(db, user_id)}


# ---------- org side ----------

def visible_hand(db: Session, row: BusinessInterest, viewer_id: str) -> bool:
    return active_user(db, row.user_id) and not blocked(db, viewer_id, row.user_id)


def hands_for_org(db: Session, slug: str, user_id: str, brief_id: str | None = None) -> list[dict[str, Any]]:
    org = S.seat_org(db, slug, user_id)
    stmt = select(BusinessInterest).where(BusinessInterest.org_id == org.id, BusinessInterest.status != "withdrawn")
    if brief_id:
        stmt = stmt.where(BusinessInterest.brief_id == brief_id)
    out = []
    for r in db.scalars(stmt.order_by(BusinessInterest.created_at)).all():
        if not visible_hand(db, r, user_id):
            continue
        b = db.get(BusinessBrief, r.brief_id)
        out.append({"id": r.id, "brief_id": r.brief_id, "brief": b.title if b else "(removed)", "note": r.note,
                    "status": r.status, "member": persona(db, r.user_id),
                    # the chat id names both people, so only the teammate in that chat gets it
                    "conversation_id": r.conversation_id if r.answered_by == user_id else None})
    return out


def answer_hand(db: Session, interest_id: str, user_id: str, accept: bool) -> BusinessInterest:
    row = db.execute(select(BusinessInterest).where(BusinessInterest.id == interest_id).with_for_update()
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if (row is None or row.status == "withdrawn" or S.seat_of(db, row.org_id, user_id) is None
            or not visible_hand(db, row, user_id)):
        raise NotFound("not found")
    org = S.get_org(db, row.org_id)
    retry = accept and row.status == "accepted" and row.conversation_id is None and row.answered_by == user_id
    if row.status != "pending" and not retry:
        raise Conflict("already answered")
    row.status = "accepted" if accept else "declined"
    row.answered_by = user_id
    if accept:
        row.conversation_id = open_dm(db, [row.user_id, user_id],
                                      f"{org.name} accepted a raised hand on Agora. Say hello.")
    if not retry:
        notify(db, row.user_id, f"business.hand_{row.status}",
               f"{org.name} {'accepted' if accept else 'declined'} your raised hand", "", {"interest_id": row.id})
    db.flush()
    return row
