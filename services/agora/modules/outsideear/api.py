"""Functions other modules may call. See README.md."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import advisers, crypto, lifecycle, service
from .conversations import started as _started  # "_" = not gated: export, deletion
from .models import Bar, Conversation, EarMessage, EarRequest, Thanks


def is_tied(db: Session, a: str, b: str) -> bool:
    """Arm's-length check: shared group (past ones too), connection or open request, co-authorship, same institution."""
    from .ties import TieInfo

    return TieInfo(db).tied(a, b)


def purge_expired(db: Session) -> int:
    """Daily job: erase expired conversations and everything about questions that ended a week ago."""
    return lifecycle.purge_expired(db)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """What this person gave Outside Ear. Nothing here says who the other side of a conversation is."""
    adv = advisers.mine(db, user_id)
    reqs = db.execute(select(EarRequest).where(EarRequest.requester_id == user_id)).scalars().all()
    convs = db.execute(select(Conversation).where((Conversation.requester_id == user_id)
                                                  | (Conversation.adviser_id == user_id))).scalars().all()
    out_convs = []
    for c in convs:
        if c.requester_id == user_id and not _started(c):
            continue
        role = "requester" if c.requester_id == user_id else "adviser"
        pid = c.requester_pid if role == "requester" else c.adviser_pid
        msgs = db.execute(select(EarMessage).where(EarMessage.conversation_id == c.id, EarMessage.author_pid == pid)
                          .order_by(EarMessage.created_at)).scalars()
        row: dict[str, Any] = {"id": c.id, "role": role, "status": c.status,
                               "my_messages": [crypto.dec_or_note(m.body_enc) for m in msgs]}
        t = db.execute(select(Thanks).where(Thanks.conversation_id == c.id)).scalar_one_or_none()
        if t is not None and role == "requester":
            row["my_thanks"] = crypto.dec_or_note(t.text_enc)
        out_convs.append(row)
    out: dict[str, Any] = {"adviser": advisers.view(db, adv) if adv else None,
                           "requests": [_request_export(r) for r in reqs], "conversations": out_convs}
    if db.execute(select(Bar.id).where(Bar.user_id == user_id)).first() is not None:
        out["removed_from_outside_ear"] = True
    return out


def _request_export(r: EarRequest) -> dict[str, Any]:
    try:
        named = service.named_of(r)
    except (crypto.InvalidToken, crypto.KeyMissing):
        named = {"text": [crypto.UNREADABLE], "people": []}
    return {"id": r.id, "topics": r.topics, "situation": crypto.dec_or_note(r.situation_enc), "status": r.status,
            "named_parties": named["text"], "named_people": named["people"]}


def delete_user_data(db: Session, user_id: str) -> None:
    lifecycle.delete_for_user(db, user_id)


def _tick(db: Session, now: datetime | None = None) -> dict[str, int]:
    return lifecycle.tick(db, now)


PERIODIC_JOBS = [("outsideear.tick", _tick, 300), ("outsideear.keep_looking", lifecycle.keep_looking, 3600),
                 ("outsideear.rotate_keys", lifecycle.rotate_keys, 86400)]
