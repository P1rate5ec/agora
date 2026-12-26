"""Helper registry: what someone can help with, when, and the on-call timer."""
from __future__ import annotations

from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow

from . import dispatch
from .models import Helper, HelpRequest, Ping
from .state import withdraw

MAX_ON_CALL_MINUTES = 240


def get_helper(db: Session, user_id: str) -> Helper | None:
    return db.execute(select(Helper).where(Helper.user_id == user_id)).scalar_one_or_none()


def _check_window(w: dict) -> None:
    try:
        start, end = dispatch._parse_hhmm(w.get("start", "")), dispatch._parse_hhmm(w.get("end", ""))
    except (ValueError, AttributeError) as exc:
        raise BadRequest("Times must look like 09:00.") from exc
    if start == end:
        raise BadRequest("A time window needs a different start and end.")
    days = w.get("days", [])
    if any(d not in range(7) for d in days):
        raise BadRequest("Days are 0 (Monday) to 6 (Sunday).")


def upsert_helper(db: Session, user_id: str, skills_text: str, instruments: list[str], languages: list[str],
                  timezone: str, windows: list[dict], active: bool = True) -> Helper:
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise BadRequest("unknown timezone") from exc
    for w in windows:
        _check_window(w)
    h = get_helper(db, user_id)
    if h is None:
        h = Helper(user_id=user_id)
        db.add(h)
    tags = list(dict.fromkeys(dispatch.tags_from(skills_text) + [dispatch.normalise(t) for t in instruments if t.strip()]))[:30]
    h.skills_text, h.instruments = skills_text, [t for t in tags if t]
    h.languages = [lang.strip().lower()[:8] for lang in languages if lang.strip()][:10]
    h.timezone, h.windows, h.active = timezone, windows[:14], active
    h.evidence = dispatch.evidence_for(db, user_id, h.instruments)
    db.flush()
    return h


def set_on_call(db: Session, user_id: str, minutes: int) -> Helper:
    """'On call now' for `minutes` (capped); 0 turns it off. Going on call also ends a pause."""
    h = get_helper(db, user_id)
    if h is None:
        raise NotFound("register as a helper first")
    minutes = max(0, min(minutes, MAX_ON_CALL_MINUTES))
    h.on_call_until = utcnow() + timedelta(minutes=minutes) if minutes else None
    if minutes:
        h.active = True
    db.flush()
    return h


def remove_helper(db: Session, user_id: str) -> None:
    """Stop being a helper: the profile goes, and requests still waiting for this person are let go."""
    h = get_helper(db, user_id)
    if h is not None:
        db.delete(h)
    rows = db.execute(select(Ping).join(HelpRequest, HelpRequest.id == Ping.request_id)
                      .where(Ping.helper_id == user_id, Ping.status == "pinged")).scalars().all()
    for p in rows:
        p.status = "closed"
        withdraw(db, user_id, p.request_id)
    db.flush()
