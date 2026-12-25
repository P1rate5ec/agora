"""Requests between a searcher and a holding group. Neither side is named until both have agreed: asking is the
searcher's agreement to be named if the group agrees; the group's yes reveals both at once."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core import release
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify
from agora.modules.moderation import api as moderation

from .cards import descriptor, holder_group, may_decide
from .models import DataCard, DataHit, DataRequest, DataSearch
from .search import group_is_hidden

REQUESTS_PER_DAY = 10
PENDING_PER_GROUP = 3  # one searcher cannot fill a group's inbox
ASK_AGAIN_AFTER = timedelta(days=90)
ANSWER_DAYS = 30
HIT_DAYS = 7  # a result can be asked about for this long


def _aware(dt: datetime | None) -> datetime:
    dt = dt or utcnow()
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def state_of(r: DataRequest) -> str:
    if r.status == "pending" and _aware(r.created_at) < utcnow() - timedelta(days=ANSWER_DAYS):
        return "expired"
    return r.status


def deals_available() -> bool:
    return release.is_running("escrow")


def _group_link(group_id: str) -> str:
    return f"/who-has-this-data?tab=group&group={group_id}"


MINE_LINK = "/who-has-this-data?tab=requests"


def _is_repeat_or_blocked(db: Session, user_id: str, card: DataCard) -> bool:
    if group_is_hidden(db, card.group_id, user_id):
        return True
    since = utcnow() - ASK_AGAIN_AFTER
    before = db.execute(select(DataRequest.id).where(
        DataRequest.searcher_id == user_id, DataRequest.card_id == card.id,
        DataRequest.status.in_(("pending", "declined", "revealed")), DataRequest.created_at >= since)).first()
    if before:
        return True
    pending = db.execute(select(func.count()).select_from(DataRequest).where(
        DataRequest.searcher_id == user_id, DataRequest.group_id == card.group_id, DataRequest.status == "pending",
        DataRequest.quiet.is_(False))).scalar_one()
    return pending >= PENDING_PER_GROUP


def request(db: Session, hit_id: str, user_id: str, message: str) -> dict:
    # the row lock makes a double tap one request (Postgres)
    hit = db.execute(select(DataHit).where(DataHit.id == hit_id).with_for_update()).scalar_one_or_none()
    if hit is None or hit.searcher_id != user_id:
        raise NotFound("result not found")
    if db.execute(select(DataRequest.id).where(DataRequest.hit_id == hit_id)).first():
        raise Conflict("already requested")
    searched = db.get(DataSearch, hit.search_id)
    if searched is None or _aware(searched.created_at) < utcnow() - timedelta(days=HIT_DAYS):
        raise NotFound("this result is too old; search again")
    message = (message or "").strip()[:2000]
    allowed, reasons = moderation.check_text(message)
    if not allowed:
        raise BadRequest("message not allowed: " + ", ".join(reasons))
    if not moderation.allow_action(db, user_id, "datafinder.request", REQUESTS_PER_DAY, 86400):
        raise HTTPException(status_code=429, detail=f"at most {REQUESTS_PER_DAY} requests per day")
    c = db.get(DataCard, hit.card_id)
    if c is None or not c.active:
        raise NotFound("dataset no longer listed")
    r = DataRequest(hit_id=hit_id, searcher_id=user_id, card_id=c.id, group_id=c.group_id, message=message,
                    status="pending", quiet=_is_repeat_or_blocked(db, user_id, c))
    db.add(r)
    db.flush()
    if not r.quiet:
        for uid in core_groups.member_ids(db, c.group_id, humans_only=True):
            if moderation.may_reach(db, user_id, uid) and may_decide(db, c, c.group_id, uid):
                notify(db, uid, "datafinder.request", "Someone is looking for data your group holds",
                       "Your group decides whether to reveal itself.",
                       {"group_id": c.group_id, "request_id": r.id, "link": _group_link(c.group_id)})
    return searcher_view(db, r)


def searcher_view(db: Session, r: DataRequest) -> dict:
    c = db.get(DataCard, r.card_id)
    status = state_of(r)
    out = {"id": r.id, "status": status, "dataset": descriptor(c) if c else None, "deal_id": r.deal_id,
           "summary": " · ".join(x for x in (c.modality, c.organism, c.size_bucket) if x) if c else "",
           "message": r.message, "created_at": _aware(r.created_at).isoformat(), "can_withdraw": status == "pending"}
    if status == "revealed":
        g = core_groups.get_group(db, r.group_id)
        out.update(group={"id": g.id, "name": g.name}, conversation_group_id=r.conversation_group_id)
    return out


def my_requests(db: Session, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    rows = db.execute(select(DataRequest).where(DataRequest.searcher_id == user_id)
                      .order_by(DataRequest.created_at.desc(), DataRequest.id).limit(limit).offset(offset)).scalars()
    return [searcher_view(db, r) for r in rows]


def withdraw(db: Session, request_id: str, user_id: str) -> dict:
    r = _locked(db, request_id)
    if r is None or r.searcher_id != user_id:
        raise NotFound("request not found")
    if state_of(r) != "pending":
        raise Conflict("this request is no longer waiting")
    r.status = "withdrawn"
    db.flush()
    return searcher_view(db, r)


def _locked(db: Session, request_id: str) -> DataRequest | None:
    db.flush()
    return db.execute(select(DataRequest).where(DataRequest.id == request_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def _searcher_fields(db: Session, user_id: str) -> list[str]:
    """A coarse hint for the group to decide on: research fields only, never a name."""
    try:
        from agora.modules.profile import api as profile

        return [str(f)[:100] for f in (profile.get_profile(db, user_id) or {}).get("fields") or []][:3]
    except Exception:  # noqa: BLE001
        return []


def _group_view(db: Session, r: DataRequest, viewer_id: str) -> dict:
    c = db.get(DataCard, r.card_id)
    status = state_of(r)
    out = {"id": r.id, "status": status, "dataset": {
               "modality": c.modality, "organism": c.organism, "size_bucket": c.size_bucket,
               "access_terms": c.access_terms} if c else None,
           "message": r.message, "message_is_untrusted": True, "created_at": _aware(r.created_at).isoformat(),
           "can_decide": status == "pending" and may_decide(db, c, r.group_id, viewer_id),
           "searcher": None, "searcher_fields": [], "conversation_group_id": None, "deal_id": r.deal_id,
           "can_propose_deal": False}
    if status == "revealed":
        u = db.get(User, r.searcher_id)
        out["searcher"] = {"user_id": r.searcher_id, "display_name": u.display_name if u else ""}
        if r.conversation_group_id and core_groups.is_member(db, r.conversation_group_id, viewer_id):
            out["conversation_group_id"] = r.conversation_group_id
        out["can_propose_deal"] = (deals_available() and not r.deal_id and may_decide(db, c, r.group_id, viewer_id))
    elif status == "pending":
        out["searcher_fields"] = _searcher_fields(db, r.searcher_id)
    return out


def _still_allowed(db: Session, r: DataRequest, user_id: str) -> bool:
    members = core_groups.member_ids(db, r.group_id, humans_only=True)
    return (moderation.may_reach(db, user_id, r.searcher_id)
            and not set(members) & set(moderation.blocked_ids(db, r.searcher_id)))


def inbox(db: Session, group_id: str, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    holder_group(db, group_id, user_id)
    rows = db.execute(select(DataRequest).where(DataRequest.group_id == group_id, DataRequest.quiet.is_(False))
                      .order_by(DataRequest.created_at.desc(), DataRequest.id).limit(limit).offset(offset)).scalars()
    blocked = set(moderation.blocked_ids(db, user_id))
    # a request from someone blocked (either way) simply is not there: showing it would say who it is from
    return [_group_view(db, r, user_id) for r in rows
            if r.searcher_id not in blocked and (r.status != "pending" or _still_allowed(db, r, user_id))]


def _request_for_decider(db: Session, request_id: str, user_id: str) -> DataRequest:
    r = _locked(db, request_id)
    if r is None or r.quiet or not core_groups.is_member(db, r.group_id, user_id):
        raise NotFound("request not found")
    if not may_decide(db, db.get(DataCard, r.card_id), r.group_id, user_id):
        raise Forbidden("only a group admin or the member who added this data can decide")
    return r


def decide(db: Session, request_id: str, user_id: str, reveal: bool) -> dict:
    r = _request_for_decider(db, request_id, user_id)
    if state_of(r) != "pending":
        raise Conflict("this request is no longer waiting")
    if not reveal:
        r.status, r.decided_by = "declined", user_id  # the searcher only learns "declined", never who
        db.flush()
        notify(db, r.searcher_id, "datafinder.declined", "A data request was declined",
               "The group stays unnamed.", {"request_id": r.id, "link": MINE_LINK})
        return _group_view(db, r, user_id)
    if not _still_allowed(db, r, user_id):  # blocks and account standing may have changed since they asked
        raise Forbidden("this request can no longer be accepted")
    c = db.get(DataCard, r.card_id)
    from agora.modules.groups import api as gapi

    conv = core_groups.create_group(db, f"Data: {c.modality if c else 'dataset'}"[:200], user_id, [],
                                    description="Private conversation opened from Who Has This Data",
                                    kind="datafinder_conversation", meta={"datafinder_request_id": r.id})
    gapi.record_origin(db, conv.id, user_id, "created", user_id, True)
    # the searcher asked for this conversation; blocks and account standing are checked as for any newcomer
    gapi.admit(db, conv.id, r.searcher_id, via="request", by_user_id=user_id)
    r.status, r.decided_by, r.conversation_group_id = "revealed", user_id, conv.id
    db.flush()
    notify(db, r.searcher_id, "datafinder.revealed", "A group said yes to your data request",
           "A private conversation is open.", {"request_id": r.id, "link": MINE_LINK})
    return _group_view(db, r, user_id)


def propose_deal(db: Session, request_id: str, user_id: str, title: str, amount_minor: int, currency: str) -> dict:
    """Optional: the revealed group proposes a draft deal (escrow; Agora never holds the money)."""
    r = _request_for_decider(db, request_id, user_id)
    if r.status != "revealed":
        raise Conflict("the group must reveal itself first")
    if r.deal_id:
        raise Conflict("a deal already exists")
    if not deals_available():
        raise Conflict("deals are switched off; agree the terms in your conversation")
    if not _still_allowed(db, r, user_id):
        raise Forbidden("a deal can no longer be proposed to this person")
    ok, reasons = moderation.check_text(title)
    if not ok:
        raise BadRequest("title not allowed: " + ", ".join(reasons))
    from agora.modules.escrow import api as escrow

    deal = escrow.create_deal(db, user_id, user_id, title, [{"amount_minor": amount_minor, "description": "Data access",
                              "condition": "both_sign_off"}], buyer_id=r.searcher_id, purpose="dataset",
                              currency=currency)
    r.deal_id = deal["id"]
    db.flush()
    return _group_view(db, r, user_id)
