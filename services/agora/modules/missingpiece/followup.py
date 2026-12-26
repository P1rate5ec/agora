"""Missing Piece jobs (hourly widening, daily follow-up) and the outcome counts for staff."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.notify import notify
from agora.jobs import each_item

from . import contact, service
from .models import MPPing, MPRequest, MPSettings, OpportunityAsk
from .reading import EXPIRE_AFTER

WIDEN_AFTER_HOURS = 72
MAX_WAVES = 4
BATCH = 200
NUDGE_AFTER = timedelta(days=7)
WINDOW = timedelta(days=90)


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def _helped():
    return select(MPPing.request_id).where(MPPing.status == "helping")


def widen_due(db: Session, now: datetime | None = None) -> int:
    """Ask the next batch for open requests nobody offered to help with inside the window. Each request is handled and
    committed on its own, and its state is read again under a lock, so a second run changes nothing."""
    now = now or utcnow()
    cutoff = now - timedelta(hours=WIDEN_AFTER_HOURS)
    ids = list(db.execute(select(MPRequest.id).where(
        MPRequest.status == "open", MPRequest.waves < MAX_WAVES, MPRequest.last_pinged_at <= cutoff,
        MPRequest.created_at > now - EXPIRE_AFTER,
        MPRequest.id.not_in(_helped())).order_by(MPRequest.last_pinged_at).limit(BATCH)).scalars())
    widened = 0
    for rid in ids:
        with each_item(db, "missingpiece request"):
            req = service.locked_request(db, rid)
            last = aware(req.last_pinged_at)
            helping = db.execute(_helped().where(MPPing.request_id == rid).limit(1)).first()
            if req.status == "open" and req.waves < MAX_WAVES and last is not None and last <= cutoff and not helping:
                if contact.mod().is_reachable(db, req.author_id):
                    service.ping_next(db, req, now)
                    widened += 1
                else:  # banned or paused author: look again after another window, ask nobody
                    req.last_pinged_at = now
    return widened


def follow_up(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily. After a week, ask the author once whether it worked out; after 60 days, close what was left open."""
    now = now or utcnow()
    done = {"nudged": 0, "expired": 0}
    old = list(db.execute(select(MPRequest.id).where(MPRequest.status == "open", MPRequest.created_at <= now - EXPIRE_AFTER)
                          .order_by(MPRequest.created_at).limit(BATCH)).scalars())
    for rid in old:
        with each_item(db, "missingpiece request"):
            req = service.locked_request(db, rid)
            if req.status == "open":
                req.status, req.closed_at = "expired", now
                done["expired"] += 1
    due = list(db.execute(select(MPRequest.id).where(
        MPRequest.status == "open", MPRequest.nudged_at.is_(None), MPRequest.created_at <= now - NUDGE_AFTER)
        .order_by(MPRequest.created_at).limit(BATCH)).scalars())
    for rid in due:
        with each_item(db, "missingpiece request"):
            req = service.locked_request(db, rid)
            if req.status == "open" and req.nudged_at is None:
                req.nudged_at = now
                notify(db, req.author_id, "missingpiece.followup", "Did you find the help you needed?",
                       "Tell us how it went, or keep your request open.", {"request_id": req.id})
                done["nudged"] += 1
    return done


def metrics(db: Session, now: datetime | None = None) -> dict[str, Any]:
    """Counts only, for staff. The success measure is `useful_in_7_days` out of `week_old`: requests whose author
    says they were solved (or partly) within seven days. Requests posted in the last 90 days."""
    now = now or utcnow()
    since, week = now - WINDOW, timedelta(days=7)
    rows = db.execute(select(MPRequest.id, MPRequest.author_id, MPRequest.created_at, MPRequest.closed_at, MPRequest.status,
                             MPRequest.helper_id).where(MPRequest.created_at >= since)).all()
    offered: dict[str, datetime] = {}
    for rid, at in db.execute(select(MPPing.request_id, func.min(MPPing.responded_at)).where(
            MPPing.status == "helping").group_by(MPPing.request_id)):
        if at is not None:
            offered[rid] = aware(at)
    out = {"posted": len(rows), "week_old": 0, "offer_in_7_days": 0, "useful_in_7_days": 0, "resolved": 0,
           "resolved_30_days_ago": 0, "still_connected": 0}
    from agora.modules.requests import api as req_api

    for r in rows:
        start = aware(r.created_at)
        if r.status == "resolved":
            out["resolved"] += 1
            if r.helper_id and r.closed_at and aware(r.closed_at) <= now - timedelta(days=30):
                out["resolved_30_days_ago"] += 1
                out["still_connected"] += int(req_api.are_connected(db, r.author_id, r.helper_id))
        if start > now - week:
            continue
        out["week_old"] += 1
        out["offer_in_7_days"] += int(r.id in offered and offered[r.id] - start <= week)
        out["useful_in_7_days"] += int(r.status == "resolved" and r.closed_at is not None and aware(r.closed_at) - start <= week)
    asks = dict(db.execute(select(MPPing.status, func.count()).where(
        MPPing.created_at >= since, MPPing.source != "board", MPPing.status != contact.WITHHELD).group_by(MPPing.status)).all())
    out.update(asked=sum(asks.values()), said_yes=asks.get("helping", 0), passed=asks.get("declined", 0) + asks.get("withdrawn", 0),
               suggested_someone=asks.get("referred", 0),
               turned_off=db.scalar(select(func.count()).select_from(MPSettings).where(MPSettings.pings_enabled.is_(False))) or 0)
    team = dict(db.execute(select(OpportunityAsk.status, func.count()).where(OpportunityAsk.created_at >= since,
                                                                                      OpportunityAsk.status != contact.WITHHELD)
                           .group_by(OpportunityAsk.status)).all())
    out.update(team_asks=sum(team.values()), team_interested=team.get("interested", 0))
    return out
