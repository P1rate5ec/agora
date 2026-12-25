"""Shared small helpers: loading with a row lock, roles, notices, events, time."""
from __future__ import annotations

import base64
import binascii
import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from agora.core import events, release
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound

from .models import BvStudy

log = logging.getLogger("agora.blindvalidation")
MAX_PAYLOAD = 1_000_000
PAYMENT_RULE = ("The lab is paid when it submits a valid result that follows the agreed protocol, never on whether "
                "the prediction was right.")
UNPAID_RULE = "This study is unpaid: no money changes hands."
PUBLISH_RULE = ("The outcome is published whatever it is. Neither side can stop it; either side can add its own "
                "reading of the outcome.")


def seal_api():
    from agora.modules.seal import api as seal

    return seal


def escrow_api():
    from agora.modules.escrow import api as escrow

    return escrow


def paid_available() -> bool:
    return release.is_running("escrow")


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def iso(dt: datetime | None) -> str | None:
    d = aware(dt)
    return d.isoformat() if d else None


def decode(data: str) -> bytes:
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BadRequest("payload must be base64") from exc
    if not 1 <= len(raw) <= MAX_PAYLOAD:
        raise BadRequest("payload must be 1 byte to 1 MB")
    return raw


def clean(text: str, what: str, max_len: int, required: bool = True) -> str:
    """Trimmed text that passed the content check; members' words are shown to others."""
    from agora.modules.moderation import api as moderation

    out = text.replace("\x00", "").strip()[:max_len]  # Postgres cannot store U+0000
    if required and not out:
        raise BadRequest(f"{what} cannot be empty")
    if out and not moderation.check_text(out)[0]:
        raise BadRequest(f"{what} breaks the content rules")
    return out


def limit(db: Session, user_id: str, action: str, count: int, seconds: int) -> None:
    from agora.modules.moderation import api as moderation

    if not moderation.allow_action(db, user_id, f"blindvalidation.{action}", count, seconds):
        raise HTTPException(status_code=429, detail="Too many of these in a short time. Try again later.")


def get_study(db: Session, study_id: str, user_id: str | None = None, lock: bool = False) -> BvStudy:
    if lock:  # re-read under a row lock so two requests cannot both act on the same state
        db.flush()
        s = db.get(BvStudy, study_id, with_for_update=True, populate_existing=True)
    else:
        s = db.get(BvStudy, study_id)
    if s is None or (user_id is not None and user_id not in (s.team_id, s.lab_id)):
        raise NotFound("study not found")
    return s


def as_role(db: Session, study_id: str, user_id: str, role: str, why: str) -> BvStudy:
    s = get_study(db, study_id, user_id, lock=True)
    if role_of(s, user_id) != role:
        raise Forbidden(why)
    return s


def role_of(s: BvStudy, user_id: str) -> str:
    return "team" if user_id == s.team_id else "lab"


def expect(s: BvStudy, *states: str) -> None:
    if s.state not in states:
        raise Conflict("this step is not possible now: the study has moved on. Reload the page to see what is next")


def emit(db: Session, s: BvStudy, fact: str) -> None:
    events.publish(db, f"blindvalidation.{fact}", {"study_id": s.id, "team_id": s.team_id, "lab_id": s.lab_id,
                                                   "state": s.state})


def notify(db: Session, user_id: str | None, title: str, s: BvStudy) -> None:
    """Title says what happened, body is the study's title (known to both). Never anything about the contents."""
    if not user_id or user_id == "deleted":
        return
    from agora.core.notify import notify as send

    send(db, user_id, "blindvalidation", title, s.title, {"study_id": s.id})


def deal_state(db: Session, s: BvStudy) -> dict[str, Any] | None:
    if not s.deal_id or not paid_available():
        return None
    return escrow_api().deal_status(db, s.deal_id)
