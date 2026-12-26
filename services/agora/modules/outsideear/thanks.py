"""Thank-yous. A note is private to the two of them. Counting it on the adviser's profile shows each of them who the
other is, so it happens only when both have said yes, one after the other."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound

from . import crypto
from . import service as s
from .conversations import conv_for, nudge
from .models import Conversation, Thanks

log = logging.getLogger("agora.outsideear")
MIN_PROFILE_TEXT = 40  # what the profile thank-you (Assists) asks for; checked here so the reason can be said plainly


def _row(db: Session, c: Conversation) -> Thanks | None:
    return db.execute(select(Thanks).where(Thanks.conversation_id == c.id)).scalar_one_or_none()


def thanks_view(db: Session, c: Conversation, role: str) -> dict[str, Any] | None:
    t = _row(db, c)
    if t is None:
        return None
    # The requester is not told about a refusal; it reads as still waiting.
    state = "asked" if role == "requester" and t.profile_state == "declined" else t.profile_state
    return {"id": t.id, "text": crypto.dec_or_note(t.text_enc), "profile": state}


def thank(db: Session, user_id: str, conv_id: str, text: str, count_on_profile: bool, reveal_ack: bool) -> dict[str, Any]:
    c, role = conv_for(db, user_id, conv_id)
    if role != "requester":
        raise NotFound(s.NOT_FOUND)
    text = (text or "").strip()
    if not 1 <= len(text) <= 1000:
        raise BadRequest("thank-you must be 1 to 1000 characters")
    s.check_text(text)
    if _row(db, c) is not None:
        raise Conflict("already thanked")
    if count_on_profile and not reveal_ack:
        raise BadRequest("a thank-you on the adviser's profile shows them who you are; confirm reveal_identity_ack")
    if count_on_profile and len(text) < MIN_PROFILE_TEXT:
        raise BadRequest(f"for a profile, say what the help was (at least {MIN_PROFILE_TEXT} characters)")
    state = "asked" if count_on_profile else "none"
    db.add(Thanks(conversation_id=c.id, adviser_id=c.adviser_id, text_enc=crypto.enc(text), profile_state=state))
    nudge(c, "adviser")
    db.flush()
    return {"thanked": True, "profile": state}


def answer_profile(db: Session, user_id: str, conv_id: str, accept: bool, reveal_ack: bool) -> dict[str, Any]:
    """The adviser answers "may this count on your profile?". Yes creates a signed thank-you under real names."""
    c, role = conv_for(db, user_id, conv_id)
    t = _row(db, c) if role == "adviser" else None
    if t is None or t.profile_state != "asked":
        raise NotFound(s.NOT_FOUND)
    if not accept:
        t.profile_state = "declined"
        db.flush()
        return {"profile": "declined"}
    if not reveal_ack:
        raise BadRequest("this shows each of you who the other is; confirm reveal_identity_ack")
    from agora.modules.assists import api as assists_api

    # "other", and no id: nothing on the profile says the help was given through Outside Ear.
    try:
        with db.begin_nested():
            made = assists_api.give(db, c.requester_id, c.adviser_id, crypto.dec(t.text_enc), context_kind="other")
    except HTTPException as exc:  # Assists switched off, or its own limits: the private note stays, ask again later
        log.info("outsideear: profile thank-you not made (%s)", exc.status_code)
        raise Conflict("this can't be added to your profile right now; the private note stays here") from None
    t.profile_state, t.via_assists = "done", True
    db.flush()
    return {"profile": "done", "assist_id": made.get("id")}
