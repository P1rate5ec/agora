"""The reality meter of a `scifi_real` tickle: members' own ratings and the cited links they weigh. No AI claims."""
from __future__ import annotations

import statistics
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound

from . import access
from .models import Tickle, TickleEvidence, TickleEvidenceVote, TickleReality

MAX_EVIDENCE = 100


def safe_url(url: str) -> str:
    url = url.strip()
    try:
        parts = urlsplit(url)
        ok = (parts.scheme in ("http", "https") and bool(parts.hostname) and not parts.username and not parts.password
              and not any(ch.isspace() or ord(ch) < 32 for ch in url) and len(url) <= 500)
    except ValueError:
        ok = False
    if not ok:
        raise BadRequest("the link must be a plain http or https address")
    return url


def reading(db: Session, t: Tickle) -> dict[str, Any]:
    """The group's view as it is now: people who left or were removed no longer count (like votes)."""
    scores = list(db.execute(select(TickleReality.score).where(
        TickleReality.tickle_id == t.id, TickleReality.user_id.in_(access.voters(db, t.group_id)))).scalars().all())
    return {"median": float(statistics.median(scores)) if scores else None, "count": len(scores)}


def mine(db: Session, tickle_id: str, user_id: str) -> int | None:
    return db.execute(select(TickleReality.score).where(TickleReality.tickle_id == tickle_id,
                                                        TickleReality.user_id == user_id)).scalar_one_or_none()


def _meter_tickle(db: Session, tickle_id: str, user_id: str, what: str) -> Tickle:
    t = access.get_tickle(db, tickle_id, user_id, lock=True)
    if t.kind != "scifi_real":
        raise BadRequest("the reality meter is only for scifi_real tickles")
    access.require_human_member(db, t, user_id, what)
    access.require_open(db, t)
    return t


def rate(db: Session, tickle_id: str, user_id: str, score: int) -> dict[str, Any]:
    t = _meter_tickle(db, tickle_id, user_id, "rate")
    row = db.execute(select(TickleReality).where(TickleReality.tickle_id == t.id,
                                                 TickleReality.user_id == user_id)).scalar_one_or_none()
    if row is None:
        db.add(TickleReality(tickle_id=t.id, user_id=user_id, score=score))
    else:
        row.score = score
    db.flush()
    return reading(db, t)


def add_evidence(db: Session, tickle_id: str, user_id: str, url: str, title: str, note: str,
                 direction: str) -> TickleEvidence:
    t = _meter_tickle(db, tickle_id, user_id, "add evidence")
    url, title, note = safe_url(url), title.strip(), note.strip()
    if len(title) < 3:
        raise BadRequest("say what the link shows")
    access.check_text(title, note)
    if db.execute(select(TickleEvidence.id).where(TickleEvidence.tickle_id == t.id, TickleEvidence.url == url)).first():
        raise Conflict("that link is already listed")
    if db.scalar(select(func.count()).select_from(TickleEvidence).where(TickleEvidence.tickle_id == t.id)) >= MAX_EVIDENCE:
        raise Conflict("this list is full")
    row = TickleEvidence(tickle_id=t.id, user_id=user_id, url=url, title=title, note=note, direction=direction)
    db.add(row)
    db.flush()
    return row


def _evidence(db: Session, evidence_id: str, user_id: str) -> tuple[Tickle, TickleEvidence]:
    row = db.get(TickleEvidence, evidence_id)
    if row is None:
        raise NotFound("evidence not found")
    t = access.get_tickle(db, row.tickle_id, user_id, lock=True)
    if access.blocked(db, user_id, row.user_id):
        raise NotFound("evidence not found")
    return t, row


def weigh(db: Session, evidence_id: str, user_id: str, verdict: str) -> TickleEvidence:
    t, row = _evidence(db, evidence_id, user_id)
    access.require_human_member(db, t, user_id, "weigh evidence")
    access.require_open(db, t)
    if row.user_id == user_id:
        raise Forbidden("others weigh the links you added")
    vote = db.execute(select(TickleEvidenceVote).where(TickleEvidenceVote.evidence_id == row.id,
                                                       TickleEvidenceVote.user_id == user_id)).scalar_one_or_none()
    if vote is None:
        db.add(TickleEvidenceVote(evidence_id=row.id, user_id=user_id, verdict=verdict))
    else:
        vote.verdict = verdict
    db.flush()
    return row


def drop(db: Session, row: TickleEvidence) -> None:
    db.execute(delete(TickleEvidenceVote).where(TickleEvidenceVote.evidence_id == row.id))
    db.delete(row)
    db.flush()


def delete_evidence(db: Session, evidence_id: str, user_id: str) -> None:
    t, row = _evidence(db, evidence_id, user_id)
    if row.user_id != user_id and not access.is_admin(db, t.group_id, user_id):
        raise Forbidden("only the person who added it or a group admin can remove it")
    drop(db, row)


def evidence_of(db: Session, t: Tickle, viewer: str) -> list[dict[str, Any]]:
    hidden = access.blocked_ids(db, viewer)
    rows = db.execute(select(TickleEvidence).where(TickleEvidence.tickle_id == t.id)
                      .order_by(TickleEvidence.created_at, TickleEvidence.id)).scalars().all()
    votes = db.execute(select(TickleEvidenceVote.evidence_id, TickleEvidenceVote.user_id, TickleEvidenceVote.verdict)
                       .where(TickleEvidenceVote.evidence_id.in_([r.id for r in rows]))).all() if rows else []
    members = set(access.voters(db, t.group_id))
    out = []
    for r in rows:
        if r.user_id in hidden:
            continue
        here = [(u, v) for e, u, v in votes if e == r.id and u in members]
        out.append({"id": r.id, "url": r.url, "title": r.title, "note": r.note, "direction": r.direction,
                    "added_by": r.user_id, "holds": sum(v == "holds" for _, v in here),
                    "weak": sum(v == "weak" for _, v in here),
                    "my_verdict": next((v for u, v in here if u == viewer), None)})
    return out
