"""Shared helpers for Settle It: loading (with a row lock), who may do what, deadlines, notifications."""
from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from .models import SIClaim, SIDispute, SIResult, SITest

log = logging.getLogger("agora.settleit")
OPEN_STATES = ("invited", "negotiating", "sealed", "lab_pending", "running")
RUNNER_VISIBLE = ("lab_pending", "running", "resulted")
WINDOW_DAYS = {"invited": 14, "negotiating": 30, "sealed": 30, "lab_pending": 14, "running": 90}
ANSWER_DAYS = 14


def publish_flag() -> bool:
    return os.environ.get("AGORA_FLAG_SETTLEIT_PUBLISH", "0") == "1"


def sha(o: Any) -> str:
    return hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite hands back naive datetimes


def parties(d: SIDispute) -> tuple[str, str]:
    return d.party_a_id, d.party_b_id


def is_party(d: SIDispute, user_id: str) -> bool:
    return user_id in parties(d)


def slot(d: SIDispute, user_id: str) -> str:
    return "A" if user_id == d.party_a_id else "B"


def other(d: SIDispute, user_id: str) -> str:
    return d.party_b_id if user_id == d.party_a_id else d.party_a_id


def party_runs(d: SIDispute) -> bool:
    return bool(d.lab_user_id) and d.lab_user_id in parties(d)


def require_party(d: SIDispute, user_id: str) -> None:
    if not is_party(d, user_id):
        raise Forbidden("only the two people in this disagreement can do this")


def blocked(db: Session, a: str, b: str) -> bool:
    from agora.modules.moderation import api as mod

    return bool(mod.is_blocked(db, a, b))


def active_human(db: Session, user_id: str) -> bool:
    u = db.get(User, user_id)
    return u is not None and not u.is_agent and u.status == "active"


def frozen(db: Session, d: SIDispute) -> bool:
    """A block or a closed account between the two: nothing moves forward; either side can still withdraw."""
    return blocked(db, d.party_a_id, d.party_b_id) or not all(active_human(db, u) for u in parties(d))


def require_live(db: Session, d: SIDispute) -> None:
    if frozen(db, d):
        raise Forbidden("this disagreement cannot move forward; you can still withdraw from it")


def check_text(*texts: str) -> None:
    from agora.modules.moderation import api as mod

    for text in texts:
        if text:
            allowed, reasons = mod.check_text(text)
            if not allowed:
                from agora.modules.moderation.api import plain_reasons

                raise BadRequest("text not allowed: " + plain_reasons(reasons))


def touch(d: SIDispute, now: datetime | None = None) -> None:
    days = WINDOW_DAYS.get(d.status)
    d.deadline_at = (now or utcnow()) + timedelta(days=days) if days else None


def end_payment(db: Session, d: SIDispute) -> bool:
    """The runner's deal is no longer needed: cancel it while nobody paid. False: money is in, so the deal stays for
    the payer and the runner to settle there (agree on a refund, or a dispute)."""
    if not d.escrow_deal_id:
        return True
    try:
        from agora.modules.escrow import api as escrow

        with db.begin_nested():
            escrow.cancel(db, d.escrow_deal_id, None, "the test it paid for was called off")
    except Exception as exc:  # noqa: BLE001 - already paid, or escrow is switched off: the disagreement still ends
        log.warning("the deal of dispute %s stays open: %s", d.id, type(exc).__name__)
        return False
    return True


def clear_runner(db: Session, d: SIDispute) -> None:
    d.escrow_deal_id = None if end_payment(db, d) else d.escrow_deal_id
    d.lab_user_id, d.lab_proposed_by, d.lab_approved_by, d.lab_accepted = None, None, [], False
    d.lab_known_by = []
    d.fee_minor, d.fee_currency, d.escrow_note, d.cancel_requested_by = None, "", "", None
    d.status = "sealed"
    touch(d)


def expire(db: Session, d: SIDispute, now: datetime | None = None) -> bool:
    """Apply silence: unanswered states lapse; an unanswered runner request goes back to choosing a runner."""
    now = aware(now or utcnow())
    if d.deadline_at is None or aware(d.deadline_at) > now:
        return False
    if d.status in ("invited", "negotiating", "sealed"):
        d.status, d.deadline_at = "expired", None
    elif d.status == "lab_pending":
        clear_runner(db, d)
    else:
        return False  # a running test is never dropped automatically; the parties decide
    db.flush()
    return True


def overdue(d: SIDispute) -> bool:
    return d.status == "running" and d.deadline_at is not None and aware(d.deadline_at) <= utcnow()


def can_see(d: SIDispute, user_id: str) -> bool:
    return is_party(d, user_id) or (user_id == d.lab_user_id and d.status in RUNNER_VISIBLE)


def load(db: Session, did: str, user_id: str, *, lock: bool = False) -> SIDispute:
    """The dispute as `user_id` may see it (else 404). `lock` takes a row lock so two requests cannot both act on the
    same old state (both signing, both approving a runner, two results)."""
    stmt = select(SIDispute).where(SIDispute.id == did)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    d = db.execute(stmt).scalar_one_or_none()
    if d is None or not can_see(d, user_id):
        raise NotFound("dispute not found")
    expire(db, d)
    if not can_see(d, user_id):
        raise NotFound("dispute not found")
    return d


def expect(d: SIDispute, *states: str, msg: str = "this step is not open right now") -> None:
    if d.status not in states:
        raise Conflict(msg)


def claim_of(db: Session, did: str, user_id: str) -> SIClaim | None:
    return db.execute(select(SIClaim).where(SIClaim.dispute_id == did, SIClaim.user_id == user_id)
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def complete(c: SIClaim | None) -> bool:
    return bool(c and c.claim.strip() and c.would_change_mind.strip() and c.prediction.strip())


def both_submitted(db: Session, d: SIDispute) -> bool:
    return all(complete(claim_of(db, d.id, u)) for u in parties(d))


def test_of(db: Session, did: str, version: int) -> SITest | None:
    return db.execute(select(SITest).where(SITest.dispute_id == did, SITest.version == version)
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def result_of(db: Session, did: str) -> SIResult | None:
    return db.execute(select(SIResult).where(SIResult.dispute_id == did)).scalar_one_or_none()


def tell(db: Session, d: SIDispute, user_id: str | None, kind: str, title: str, **data: Any) -> None:
    if not user_id or user_id.startswith("deleted"):
        return
    notify(db, user_id, kind, title, d.topic[:200], {"dispute_id": d.id, **data})
