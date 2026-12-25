"""Intro requests: paid plans only, a monthly quota, and only to members who opted in to that category.

What an organisation can learn is kept to the minimum:
- Someone who never opted in, paused, or cannot be reached gets the same refusal as an id that does not exist, and
  message problems are reported before anyone is looked up.
- A repeat to someone already asked (or who declined recently), and a request to someone who muted the organisation or
  blocked somebody on its team, looks exactly like a sent request and counts against the quota, but is never delivered.
  So nobody can see that a member opted out, muted or blocked them after the first contact.
- A follow-up to a raised hand (pen name) is never refused either. Otherwise the pattern of categories a pen name
  accepts could be compared with the pattern of a profile (real name), and tie the two together.
- The organisation sees "sent" or "accepted", never "declined", opt-out or deletion.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.models import User
from agora.core.notify import notify

from . import plans as P
from . import service as S
from .billing import limits, verified_badge
from .models import BusinessInterest, BusinessIntro, BusinessOrg
from .outreach import open_dm, optin_row, persona, seat_ids
from .safety import aware, blocked, check_text, lock_org

NOT_AVAILABLE = "this member is not taking intro requests for that"
NEEDS_PLAN = "intro requests need a paid plan; members can still raise their hand on your briefs"
REFUSED_PER_DAY = 25
QUIET_DAYS = 90  # after a decline, repeats are quietly held for this long


def month_start() -> datetime:
    return datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def used(db: Session, org_id: str) -> int:
    return db.scalar(select(func.count()).select_from(BusinessIntro).where(
        BusinessIntro.org_id == org_id, BusinessIntro.status != "refused",
        BusinessIntro.created_at >= month_start())) or 0


def _refused_today(db: Session, org_id: str) -> int:
    return db.scalar(select(func.count()).select_from(BusinessIntro).where(
        BusinessIntro.org_id == org_id, BusinessIntro.status == "refused",
        BusinessIntro.created_at >= datetime.now(UTC) - timedelta(days=1))) or 0


def _reach(db: Session, org: BusinessOrg, sender_id: str, user_id: str, category: str) -> str:
    """"yes", "no" (not taking such requests at all) or "quiet" (not from this organisation: they must not find out).
    Every check always runs, so the time taken says little about which one failed."""
    target = db.get(User, user_id)
    optin = optin_row(db, user_id, lock=True)
    team = seat_ids(db, org.id)
    blocks = [blocked(db, member, user_id) for member in {sender_id, *team}]
    if (target is None or target.is_agent or target.status != "active" or not target.adult_confirmed
            or optin is None or optin.paused or category not in optin.categories or user_id in team):
        return "no"
    return "quiet" if any(blocks) or org.id in (optin.muted_orgs or []) else "yes"


def _repeat(db: Session, org_id: str, user_id: str) -> bool:
    quiet_since = datetime.now(UTC) - timedelta(days=QUIET_DAYS)
    rows = db.scalars(select(BusinessIntro).where(BusinessIntro.org_id == org_id, BusinessIntro.user_id == user_id,
                                                  BusinessIntro.status.in_(("pending", "accepted", "declined"))))
    return any(r.status != "declined" or aware(r.responded_at or r.created_at) > quiet_since for r in rows)


def send(db: Session, slug: str, sender_id: str, category: str, message: str,
         user_id: str | None = None, hand_id: str | None = None) -> BusinessIntro | None:
    """None = refused (the caller answers 403 NOT_AVAILABLE; the attempt is still recorded)."""
    org = S.seat_org(db, slug, sender_id)
    if category not in P.CATEGORIES:
        raise BadRequest("unknown category")
    if bool(user_id) == bool(hand_id):
        raise BadRequest("choose one person")
    check_text(message)
    org = lock_org(db, org.id) or org
    quota = limits(org)["contacts_per_month"]
    if quota == 0:
        raise Forbidden(NEEDS_PLAN)
    if used(db, org.id) >= quota:
        raise Conflict("monthly intro quota reached")
    if _refused_today(db, org.id) >= REFUSED_PER_DAY:
        raise Conflict("too many requests could not be sent today; try again tomorrow")
    if hand_id:
        hand = db.get(BusinessInterest, hand_id)
        if hand is None or hand.org_id != org.id or hand.status == "withdrawn" or blocked(db, sender_id, hand.user_id):
            raise NotFound("raised hand not found")
        user_id = hand.user_id
    assert user_id
    reach = _reach(db, org, sender_id, user_id, category)
    repeat = _repeat(db, org.id, user_id)
    if reach == "no" and not repeat and not hand_id:
        db.add(BusinessIntro(org_id=org.id, sender_id=sender_id, user_id="", category=category, message="",
                             status="refused"))
        db.flush()
        return None
    delivered = reach == "yes" and not repeat
    row = BusinessIntro(org_id=org.id, sender_id=sender_id, user_id=user_id if delivered else "", category=category,
                        message=message, hand_id=hand_id or "", status="pending" if delivered else "suppressed")
    db.add(row)
    db.flush()
    if delivered:
        badge = " (verified)" if verified_badge(org) else ""
        notify(db, user_id, "business.intro", f"Intro request from {org.name} ({category.replace('_', ' ')})",
               message[:280] + f"\n\nSent by {org.name}{badge} through Agora. "
               "Stop all business intros any time on the Business page.",
               {"intro_id": row.id, "org": org.slug, "stop_all": "/v1/business/me/stop-all"})
    return row


def _open_for_answer(db: Session, row: BusinessIntro, user_id: str) -> BusinessOrg | None:
    """The organisation, if the request can still be accepted: active, and its sender still on the team."""
    org = db.get(BusinessOrg, row.org_id)
    sender = db.get(User, row.sender_id) if row.sender_id else None
    if (org is None or org.status != "active" or sender is None or sender.status != "active"
            or S.seat_of(db, org.id, row.sender_id) is None or blocked(db, user_id, row.sender_id)):
        return None
    return org


def received(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.scalars(select(BusinessIntro).where(
        BusinessIntro.user_id == user_id, BusinessIntro.status.in_(("pending", "accepted", "declined")))
        .order_by(BusinessIntro.created_at.desc()))
    out = []
    for i in rows:
        o = db.get(BusinessOrg, i.org_id)
        out.append({"id": i.id, "org": o.name if o else "(removed)", "slug": o.slug if o else None,
                    "verified": bool(o and verified_badge(o)), "category": i.category, "message": i.message,
                    "status": i.status, "conversation_id": i.conversation_id,
                    "open": i.status == "pending" and _open_for_answer(db, i, user_id) is not None})
    return out


def sent(db: Session, slug: str, viewer_id: str) -> list[dict[str, Any]]:
    org = S.seat_org(db, slug, viewer_id)
    rows = db.scalars(select(BusinessIntro).where(BusinessIntro.org_id == org.id, BusinessIntro.status != "refused")
                      .order_by(BusinessIntro.created_at.desc()).limit(200))
    out = []
    for r in rows:
        hand = db.get(BusinessInterest, r.hand_id) if r.hand_id else None
        visible = hand is not None and hand.status != "withdrawn" and not blocked(db, viewer_id, hand.user_id)
        out.append({"id": r.id, "category": r.category, "message": r.message,
                    "status": "accepted" if r.status == "accepted" else "sent",
                    "to": persona(db, hand.user_id)["pen_name"] if visible else None,
                    "conversation_id": r.conversation_id if r.sender_id == viewer_id else None,
                    "created_at": r.created_at.isoformat() if r.created_at else None})
    return out


def answer(db: Session, intro_id: str, user_id: str, accept: bool) -> BusinessIntro:
    row = db.execute(select(BusinessIntro).where(BusinessIntro.id == intro_id).with_for_update()
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if row is None or row.user_id != user_id or row.status in ("suppressed", "refused"):
        raise NotFound("intro not found")
    retry = accept and row.status == "accepted" and row.conversation_id is None
    if row.status != "pending" and not retry:
        raise Conflict("already answered")
    org = _open_for_answer(db, row, user_id) if accept else None
    if accept and org is None:
        raise Conflict("this request is no longer open")
    row.status = "accepted" if accept else "declined"
    row.responded_at = datetime.now(UTC)
    if accept and org is not None:
        # No pen name in the chat: it would tie the pen name to the account.
        row.conversation_id = open_dm(db, [user_id, row.sender_id],
                                      f"An intro request from {org.name} was accepted on Agora. Say hello.")
        if not retry:
            notify(db, row.sender_id, "business.intro_accepted", "Intro accepted",
                   "A direct chat is open.", {"intro_id": row.id, "org": org.slug})
    db.flush()
    return row
