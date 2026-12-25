"""The work itself: the seller delivers a step, the buyer may send it back with what is missing."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict
from agora.core.ids import utcnow

from . import compliance
from .base import HEX64, _expect, get_milestone, locked, record, tell
from .models import EscrowDeal, EscrowMilestone

AUTOMATIC = ("hash_match", "seal_unsealed", "referee_check", "score_threshold")
MAX_FILES = 200


def clean_hashes(file_hashes: list[str] | None) -> list[str]:
    hashes = list(dict.fromkeys(str(h).strip().lower() for h in (file_hashes or [])))
    if any(not HEX64.match(h) for h in hashes):
        raise BadRequest("file hashes must be SHA-256 hex digests")
    if len(hashes) > MAX_FILES:
        raise BadRequest(f"at most {MAX_FILES} files per delivery; put them in one archive")
    return hashes


def _may_replace(db: Session, ms: EscrowMilestone, hashes: list[str], seal_id: str | None) -> bool:
    """A delivery whose agreed automatic check fails can be corrected by the seller: nobody else could ever move it."""
    from .settlement import condition_met

    ev = ms.evidence or {}
    new = hashes != list(ev.get("sha256") or []) or seal_id != ev.get("seal_id")
    return new and ms.condition in AUTOMATIC and not condition_met(db, ms)[0]


def deliver(db: Session, deal_id: str, milestone_id: str, user_id: str, file_hashes: list[str] | None = None,
            seal_id: str | None = None, note: str = "") -> EscrowMilestone:
    deal, _role = locked(db, deal_id, user_id, "seller")  # a time-out refund of this step may be running
    ms = get_milestone(db, deal, milestone_id)
    hashes = clean_hashes(file_hashes)
    again = ms.state == "delivered" and deal.state == "in_progress" and _may_replace(db, ms, hashes, seal_id)
    if ms.state == "delivered" and not again:
        return ms
    _expect(deal, "funded", "in_progress")
    if ms.state != "pending" and not again:
        raise Conflict(f"milestone is {ms.state}")
    old = ms.evidence or {}
    if ms.condition == "deadline" and ms.deadline and utcnow() > _last_moment(deal, ms):
        raise Conflict("the milestone deadline has passed")
    if deal.state == "funded":
        record(db, deal, user_id, "started", "in_progress")
    # results other modules recorded for THIS delivery stay; for a new version of the work they are void
    kept = {k: old[k] for k in ("rounds", "changes", "deadline_extra_seconds") if k in old}
    if not again and "changes" not in old:
        kept.update({k: old[k] for k in ("score", "score_source", "referee") if k in old})
    ms.evidence = {**kept, "sha256": hashes, "seal_id": seal_id, "note": note[:2000],
                   "delivered_at": utcnow().isoformat(), "seller_signoff": True}
    ms.state = "delivered"
    record(db, deal, user_id, "delivered", None, milestone_id=ms.id, files=len(hashes), replaced=again)
    tell(db, deal, ("buyer",), "escrow_delivered", "A step was delivered: have a look", but=user_id)
    return ms


def _last_moment(deal: EscrowDeal, ms: EscrowMilestone) -> datetime:
    from .rules import _deadline

    due = _deadline(deal, ms)
    assert due is not None  # only asked for a step that has a deadline
    return due


def request_changes(db: Session, deal_id: str, milestone_id: str, user_id: str, note: str) -> EscrowMilestone:
    """The buyer sends a delivery back with what is missing, a limited number of times. The seller gets at least one
    more review window to answer: asking for changes late must not run a deadline out."""
    from .rules import review_window

    if not note.strip():
        raise BadRequest("say what should change")
    deal, _role = locked(db, deal_id, user_id, "buyer")
    ms = get_milestone(db, deal, milestone_id)
    _expect(deal, "in_progress")
    if ms.state != "delivered":
        raise Conflict("only a delivered step can be sent back")
    ev: dict[str, Any] = dict(ms.evidence or {})
    rounds = int(ev.get("rounds") or 0) + 1
    limit = compliance.get_config().max_change_rounds
    if rounds > limit:
        raise Conflict(f"you already asked for changes {limit} times; approve the delivery or open a dispute")
    now = utcnow()
    history = [*(ev.get("changes") or []), {"note": note.strip()[:2000], "at": now.isoformat(),
                                            "delivered_at": ev.get("delivered_at"), "sha256": ev.get("sha256") or []}]
    extra = {k: ev[k] for k in ("deadline_extra_seconds",) if k in ev}
    ms.evidence = {**extra, "rounds": rounds, "changes": history,
                   "changes_due": (now + max(review_window(deal), timedelta(hours=24))).isoformat()}
    ms.state = "pending"
    record(db, deal, user_id, "changes_requested", None, milestone_id=ms.id, round=rounds)
    tell(db, deal, ("seller",), "escrow_changes", "The buyer asked for changes to a delivery", but=user_id)
    return ms
