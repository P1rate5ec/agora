"""Survey builder, publishing, closing, targeting and member preferences. Answering: taking.py. Results: results.py."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import groups as cg
from agora.core.auth import ADULT_ONLY_DETAIL
from agora.core.config import get_settings
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import billing
from .billing import ad_price_minor, price_currency, price_minor
from .models import Survey, SurveyPrefs, SurveyResponse
from .validation import MAX_QUESTIONS, check_text, validate_questions

__all__ = ["MAX_QUESTIONS", "ad_price_minor", "price_currency", "price_minor"]

MAX_LIVE_PER_OWNER = 3
POLL_NOTICES_PER_DAY = 3
MAX_DRAFTS_PER_OWNER = 50
MIN_K_AGORA, MIN_K_GROUP = 5, 5  # below 5, the only total a small poll could show is "everyone agreed"
DEFAULT_K_AGORA = 10
MAX_RETENTION_DAYS = 3 * 365
MAX_POLL_DAYS = 90


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def keyed(text: str) -> str:
    s = get_settings()
    return hmac.new((s.secrets_key or s.internal_webhook_secret).encode(), text.encode(), hashlib.sha256).hexdigest()


def tag_for(survey: Survey, user_id: str, purpose: str = "") -> str:
    """Keyed, per-survey pseudonymous tag. Without the server secret a DB reader cannot link it to a user.
    Every purpose ("start", "report", "react"; "" is the answer itself) has its own tag: a table that a person can be
    traced in by other means (a report also sits in the moderation queue under their name) must not lead to answers."""
    return keyed(f"surveys:{purpose}:{survey.salt}:{user_id}" if purpose else f"surveys:{survey.salt}:{user_id}")


# ---------- lookups ----------

def settle(db: Session, s: Survey) -> Survey:
    """Close a survey whose time is up (before the periodic job gets to it) and tell the owner once."""
    if s.status in ("live", "paused") and s.closes_at and aware(s.closes_at) <= utcnow():
        s.status = "closed"
        notify(db, s.owner_id, "surveys.closed", "Your survey has closed", s.title, {"survey_id": s.id})
        db.flush()
    return s


def get_survey(db: Session, survey_id: str, *, lock: bool = False) -> Survey:
    """`lock`: take the row lock (Postgres) so caps, counters and one-time actions cannot race."""
    s = db.get(Survey, survey_id, with_for_update=lock or None, populate_existing=lock)
    if s is None:
        raise NotFound("survey not found")
    return settle(db, s)


def owned(db: Session, survey_id: str, user_id: str, *, lock: bool = False) -> Survey:
    s = get_survey(db, survey_id, lock=lock)
    if s.owner_id != user_id:
        raise NotFound("survey not found")  # same answer as missing: no existence oracle
    return s


def mine(db: Session, user_id: str) -> list[Survey]:
    rows = db.scalars(select(Survey).where(Survey.owner_id == user_id).order_by(Survey.created_at.desc())).all()
    return [settle(db, s) for s in rows]


# ---------- builder ----------

def create(db: Session, owner_id: str, data: dict) -> Survey:
    audience = data.get("audience") or "agora"
    if audience not in ("agora", "group"):
        raise BadRequest("audience must be agora or group")
    group_id = data.get("group_id")
    if audience == "group":
        if not group_id:
            raise BadRequest("choose the group for this poll")
        cg.require_member(db, group_id, owner_id)
    elif group_id:
        cg.require_group_admin(db, group_id, owner_id)  # the team pays from its group wallet
    drafts = db.scalar(select(func.count()).select_from(Survey).where(
        Survey.owner_id == owner_id, Survey.status == "draft"))
    if drafts >= MAX_DRAFTS_PER_OWNER:
        raise Conflict("delete some drafts first")
    s = Survey(owner_id=owner_id, audience=audience, group_id=group_id, title="", salt=secrets.token_hex(16),
               min_k=DEFAULT_K_AGORA if audience == "agora" else MIN_K_GROUP)
    db.add(s)
    _apply(s, data)
    db.flush()
    return s


def update(db: Session, survey_id: str, owner_id: str, data: dict) -> Survey:
    s = owned(db, survey_id, owner_id, lock=True)
    if s.status != "draft":
        raise Conflict("only drafts can be edited; duplicate this survey to change it")
    was = s.sponsored
    _apply(s, data)
    if s.sponsored != was and s.price_minor > 0:  # another price list: a card payment for the old kind goes back
        s.price_minor = 0
        billing.return_unused(db, s)
    db.flush()
    return s


COPIED = ("audience", "group_id", "description", "questions", "targeting", "consent_text", "ethics", "raw_export",
          "retention_days", "min_k", "sponsored", "sponsor_name", "duration_days")


def duplicate(db: Session, survey_id: str, owner_id: str) -> Survey:
    """A new draft with the same questions and settings; no answers, comments or payment are carried over."""
    s = owned(db, survey_id, owner_id)
    fresh = create(db, owner_id, {"audience": s.audience, "group_id": s.group_id})
    for key in COPIED:
        setattr(fresh, key, getattr(s, key))
    fresh.title = f"{s.title[:190]} (copy)" if s.title else ""
    db.flush()
    return fresh


def _apply(s: Survey, data: dict) -> None:
    data = {k: v for k, v in data.items() if v is not None}
    if "title" in data:
        s.title = str(data["title"]).strip()[:200]
    if "description" in data:
        s.description = str(data["description"])[:5000]
    if "questions" in data:
        s.questions = validate_questions(list(data["questions"])) if data["questions"] else []
    if "targeting" in data:
        t = data["targeting"]
        s.targeting = {"fields": _norm_tags(t.get("fields")), "topics": _norm_tags(t.get("topics"))}
    if "consent_text" in data:
        s.consent_text = str(data["consent_text"])[:10000]
    if "ethics" in data:
        e = data["ethics"]
        s.ethics = {k: str(e.get(k) or "")[:300] for k in ("board", "protocol_id", "contact", "institution")}
        check_text(*s.ethics.values())
        s.ethics["approved"] = bool(e.get("approved"))
    if "raw_export" in data:
        s.raw_export = bool(data["raw_export"])
    if "retention_days" in data:
        s.retention_days = max(1, min(int(data["retention_days"]), MAX_RETENTION_DAYS))
    if "sponsored" in data:
        if data["sponsored"] and s.audience != "agora":
            raise BadRequest("only Agora-wide surveys can be sponsored")
        s.sponsored = bool(data["sponsored"])
    if "sponsor_name" in data:
        s.sponsor_name = str(data["sponsor_name"]).strip()[:200]
    if "min_k" in data:
        floor = MIN_K_AGORA if s.audience == "agora" else MIN_K_GROUP
        s.min_k = max(floor, min(int(data["min_k"]), 100))
    check_text(s.title, s.description, s.consent_text, s.sponsor_name)


def _validate_for_publish(s: Survey) -> None:
    if len(s.title) < 3 or not s.questions:
        raise BadRequest("add a title and at least one question first")
    if all(q["type"] == "attention" for q in s.questions):
        raise BadRequest("add a question besides the attention check")
    if s.audience == "agora":
        if len(s.consent_text.strip()) < 30:
            raise BadRequest("Agora-wide surveys need consent text (what it is for, who sees what, how to withdraw)")
        if s.ethics.get("approved") and not (s.ethics.get("board") and s.ethics.get("protocol_id")):
            raise BadRequest("an ethics approval needs the board name and protocol id")
        if s.sponsored and len(s.sponsor_name) < 2:
            raise BadRequest("a sponsored survey must name its sponsor")


def publish(db: Session, survey_id: str, owner_id: str, pay: str = "wallet", client: str | None = None,
            user_agent: str | None = None) -> dict:
    """`pay`: "wallet" (balance, or a top-up when it is short) | "card" (this price, once). Money already paid by card for
    this survey is always used first."""
    db.execute(select(User.id).where(User.id == owner_id).with_for_update())  # the live limit, one publish at a time
    s = owned(db, survey_id, owner_id, lock=True)
    if s.status != "draft":
        raise Conflict("survey is not a draft")
    _validate_for_publish(s)
    if s.audience == "group":
        cg.require_member(db, s.group_id, owner_id)
    elif not db.get(User, owner_id).adult_confirmed:  # posting across Agora is a paid feature: 18+
        raise Forbidden(ADULT_ONLY_DETAIL)
    live = db.scalar(select(func.count()).select_from(Survey).where(
        Survey.owner_id == owner_id, Survey.status.in_(("live", "paused", "in_review"))))
    if live >= MAX_LIVE_PER_OWNER:
        raise Conflict(f"at most {MAX_LIVE_PER_OWNER} open surveys at a time; close one first")
    if s.audience == "agora" and not s.paid:
        pending = billing.take_payment(db, s, owner_id, pay, client, user_agent)
        if pending:
            return pending  # route answers 402; the checkout row is committed so the webhook can find it
    if s.sponsored:
        s.status, s.review_status = "in_review", "pending"  # Agora reviews every ad before it goes live
        db.flush()
        return {"status": "in_review", "survey_id": s.id}
    go_live(s)
    if s.audience == "group":
        for uid in _to_tell(db, s.group_id, owner_id):
            if uid != owner_id:
                notify(db, uid, "surveys.group_poll", "New anonymous poll in your group", s.title,
                       {"survey_id": s.id, "group_id": s.group_id})
    db.flush()
    return {"status": "live", "survey_id": s.id, "closes_at": s.closes_at.isoformat()}


def _to_tell(db: Session, group_id: str, owner_id: str) -> list[str]:
    """Who hears about a new group poll: nobody who blocked, muted or restricted its maker (or is blocked by them), and
    nobody once its maker announced POLL_NOTICES_PER_DAY polls today (opening and closing polls is not a way to ring)."""
    from agora.modules.moderation import api as mod

    if not mod.allow_action(db, owner_id, "surveys.group_notice", POLL_NOTICES_PER_DAY, 86400):
        return []
    blocked = mod.blocked_ids(db, owner_id)
    return [uid for uid in cg.member_ids(db, group_id, humans_only=True) if uid not in blocked
            and owner_id not in mod.muted_ids(db, uid) and owner_id not in mod.restricted_ids(db, uid)]


def go_live(s: Survey) -> None:
    now = utcnow()
    s.status, s.opens_at, s.closes_at = "live", now, now + timedelta(days=s.duration_days)


def close(db: Session, survey_id: str, owner_id: str) -> Survey:
    """Close early. An ad still waiting for review never ran, so it is refunded."""
    s = owned(db, survey_id, owner_id, lock=True)
    if s.status not in ("live", "paused", "in_review"):
        raise Conflict("survey is not open")
    if s.status == "in_review":
        billing.refund(db, s, "withdrawn before review")
        s.review_status = "none"
    s.status, s.closes_at = "closed", utcnow()
    db.flush()
    return s


def extend(db: Session, survey_id: str, owner_id: str, days: int) -> Survey:
    """Keep a free group poll open longer. A paid survey runs for the days its price covers."""
    s = owned(db, survey_id, owner_id, lock=True)
    if s.audience != "group":
        raise Conflict("an Agora-wide survey runs for the days its posting price covers; duplicate it to run again")
    if s.status != "live":
        raise Conflict("only an open poll can be extended")
    if s.duration_days + days > MAX_POLL_DAYS:
        raise BadRequest(f"a poll can run for at most {MAX_POLL_DAYS} days")
    s.duration_days += days
    s.closes_at = aware(s.closes_at) + timedelta(days=days)
    db.flush()
    return s


def delete(db: Session, survey_id: str, owner_id: str) -> None:
    """Owner erases the survey and every answer, at any time (research data deletion)."""
    s = owned(db, survey_id, owner_id, lock=True)
    if s.status == "in_review":
        billing.refund(db, s, "deleted before review")
    billing.return_unused(db, s)
    erase(db, s)


def erase(db: Session, s: Survey) -> None:
    for r in db.execute(select(SurveyResponse).where(SurveyResponse.survey_id == s.id)).scalars():
        db.delete(r)
    from .models import SurveyComment, SurveyReaction, SurveyReport, SurveyStart
    for model in (SurveyStart, SurveyReport, SurveyReaction, SurveyComment):
        for r in db.execute(select(model).where(model.survey_id == s.id)).scalars():
            db.delete(r)
    db.delete(s)
    db.flush()


def _norm_tags(xs: Any) -> list[str]:
    return sorted({str(x).strip().lower()[:80] for x in (xs or []) if str(x).strip()})[:20]


# ---------- targeting ----------

def interests_of(db: Session, user_id: str) -> set[str]:
    tags: set[str] = set()
    try:
        from agora.modules.matching import api as m
        tags |= {f.lower() for f in m.fields_of(db, user_id)}
    except Exception:  # noqa: BLE001, S110 - matching missing: rely on profile + prefs
        pass
    try:
        from agora.modules.profile import api as p
        prof = p.get_profile(db, user_id) or {}
        for key in ("fields", "topics", "methods"):
            tags |= {str(x).lower() for x in prof.get(key) or []}
    except Exception:  # noqa: BLE001, S110
        pass
    pref = prefs_row(db, user_id)
    if pref:
        tags |= {str(x).lower() for x in pref.interests or []}
    return tags


def matches(db: Session, s: Survey, user_id: str) -> bool:
    wanted = set(s.targeting.get("fields", [])) | set(s.targeting.get("topics", []))
    return not wanted or bool(wanted & interests_of(db, user_id))


def reach_estimate(db: Session, survey_id: str, owner_id: str) -> dict:
    """Coarse bucket only, so an owner cannot count or single out members by narrowing the targeting."""
    s = owned(db, survey_id, owner_id)
    ids = db.execute(select(SurveyPrefs.user_id).where(SurveyPrefs.opted_in.is_(True))).scalars().all()
    n = sum(1 for uid in ids if uid != owner_id and matches(db, s, uid))
    # The edges of the buckets move a little per targeting, so filling a bucket with friends does not count one member.
    n += int(keyed("surveys:reach:" + json.dumps(s.targeting, sort_keys=True)), 16) % 11 - 5
    bucket = "fewer than 25" if n < 25 else "25 to 100" if n < 100 else "100 to 500" if n < 500 else "500 or more"
    return {"survey_id": s.id, "reach": bucket}


# ---------- prefs ----------

def prefs_row(db: Session, user_id: str) -> SurveyPrefs | None:
    return db.execute(select(SurveyPrefs).where(SurveyPrefs.user_id == user_id)).scalar_one_or_none()


def set_prefs(db: Session, user_id: str, opted_in: bool | None, interests: list[str] | None,
              show_sponsored: bool | None = None) -> dict:
    row = prefs_row(db, user_id)
    if row is None:
        row = SurveyPrefs(user_id=user_id, opted_in=False, interests=[])
        db.add(row)
    if opted_in is not None:
        row.opted_in = bool(opted_in)
    if interests is not None:
        row.interests = _norm_tags(interests)
    if show_sponsored is not None:
        row.show_sponsored = bool(show_sponsored)
    db.flush()
    return get_prefs(db, user_id)


def get_prefs(db: Session, user_id: str) -> dict:
    row = prefs_row(db, user_id)
    return {"opted_in": bool(row and row.opted_in), "interests": (row.interests if row else []),
            "show_sponsored": bool(row.show_sponsored) if row else True}


def blocked(db: Session, a: str, b: str) -> bool:
    try:
        from agora.modules.moderation import api as mod
    except ImportError as exc:  # the block check cannot run: refuse rather than ignore blocks
        raise HTTPException(status_code=503, detail="the safety check is unavailable; try again later") from exc
    return mod.is_blocked(db, a, b)
