"""Shared helpers: row locks, who may reach whom, display names, deadlines, limits."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from .models import PAClaim, PAProfile, PARequest, PASubmission

LIVE_CLAIMS = ("pending", "assigned", "accepted")
RESUBMIT_DAYS = 7


def aware(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=UTC)


def past(d: datetime | None, now: datetime | None = None) -> bool:
    return d is not None and (now or utcnow()) > aware(d)  # type: ignore[operator]


def lock_request(db: Session, rid: str, what: str = "request not found") -> PARequest:
    """Every state change of a request, its claims and its submissions serialises on the request row."""
    r = db.execute(select(PARequest).where(PARequest.id == rid).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    if r is None:
        raise NotFound(what)
    return r


def lock_claim(db: Session, cid: str) -> tuple[PAClaim, PARequest]:
    c = db.get(PAClaim, cid)
    if c is None:
        raise NotFound("claim not found")
    r = lock_request(db, c.request_id, "claim not found")
    db.refresh(c)
    return c, r


def lock_submission(db: Session, sid: str) -> tuple[PASubmission, PARequest]:
    s = db.get(PASubmission, sid)
    if s is None:
        raise NotFound("submission not found")
    r = lock_request(db, s.request_id, "submission not found")
    db.refresh(s)
    return s, r


def may_reach(db: Session, a: str, b: str) -> bool:
    from agora.modules.moderation import api as mod

    return bool(mod.may_reach(db, a, b))


def reachable_from(db: Session, me: str, others: Iterable[str]) -> set[str]:
    """`may_reach` for a whole list in a few queries; the pair rule is only asked where a younger member is involved."""
    from agora.modules.moderation import api as mod

    ids = set(others)
    if not ids:
        return set()
    ok = set(mod.reachable_ids(db, ids)) - set(mod.blocked_ids(db, me))
    young = set(mod.minor_ids(db, ok | {me}))
    return {u for u in ok if u == me or (me not in young and u not in young) or mod.may_reach(db, me, u)}


def is_adult(db: Session, user_id: str) -> bool:
    u = db.get(User, user_id)
    return bool(u and u.adult_confirmed)


def require_adult(db: Session, user_id: str) -> None:
    if not is_adult(db, user_id):
        raise Forbidden("paid requests are only for members aged 18 or older")


def limit(db: Session, user_id: str, action: str, per_day: int) -> None:
    from agora.modules.moderation import api as mod

    if not mod.allow_action(db, user_id, f"proam.{action}", per_day, 86400):
        raise HTTPException(status_code=429, detail="you have done that too often today; try again tomorrow")


def names(db: Session, user_ids: Iterable[str]) -> dict[str, str]:
    ids = set(user_ids) - {"deleted"}
    if not ids:
        return {}
    return {i: n for i, n in db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))}


def profiles_by_user(db: Session, user_ids: Iterable[str]) -> dict[str, PAProfile]:
    ids = set(user_ids)
    if not ids:
        return {}
    return {p.user_id: p for p in db.execute(select(PAProfile).where(PAProfile.user_id.in_(ids))).scalars()}


def resubmit_until(last: PASubmission | None) -> datetime | None:
    """After a turned-down submission there is time to send a better one, even past the deadline."""
    if last is None or last.status != "rejected" or last.decided_at is None:
        return None
    return aware(last.decided_at) + timedelta(days=RESUBMIT_DAYS)  # type: ignore[operator]


def latest_submissions(db: Session, claim_ids: Iterable[str]) -> dict[str, PASubmission]:
    ids = set(claim_ids)
    out: dict[str, PASubmission] = {}
    if ids:
        for s in db.execute(select(PASubmission).where(PASubmission.claim_id.in_(ids))
                            .order_by(PASubmission.created_at, PASubmission.id)).scalars():
            out[s.claim_id] = s
    return out


def about(r: PARequest, note: str) -> str:
    """A notification body that says which request it is, then what was said."""
    return (f"{r.title[:80]}: {note}" if note else r.title)[:200]


def tell(db: Session, user_id: str, kind: str, r: PARequest, title: str, body: str = "", **data: str) -> None:
    if user_id != "deleted":
        # The notification opens the tab where this person has something to see.
        link = "/pro-am?tab=" + ("requests" if user_id == r.requester_id else "work")
        notify(db, user_id, kind, title, body or r.title[:200], {"request_id": r.id, "link": link, **data})
