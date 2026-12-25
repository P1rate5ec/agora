"""Finding and locking a proposal for somebody who may see or change it."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound
from agora.core.groups import is_member
from agora.core.ids import utcnow

from . import locking
from .models import ScoreProposal
from .parties import admin_side


def _sides(p: ScoreProposal) -> tuple[str, str]:
    return p.model_group_id, p.data_group_id


def get(db: Session, pid: str, user_id: str) -> ScoreProposal:
    """The proposal, for members of either group. The invited group sees it once the asking group stands behind it."""
    p = db.get(ScoreProposal, pid)
    if p is None or not any(is_member(db, g, user_id) and shown_to(p, g) for g in _sides(p)):
        raise NotFound("this score was not found")
    return p


def shown_to(p: ScoreProposal, group_id: str) -> bool:
    return group_id == (p.asked_by or group_id) or p.asked_by in (p.approvals or {})


def lock(db: Session, pid: str) -> ScoreProposal | None:
    with locking.limited_wait(db):
        return db.execute(select(ScoreProposal).where(ScoreProposal.id == pid).with_for_update()
                          .execution_options(populate_existing=True)).scalar_one_or_none()


def _locked(db: Session, pid: str, user_id: str, pair: bool = False) -> tuple[ScoreProposal, str]:
    """(freshly read and locked proposal, the group the caller acts for). `pair`: for steps that count the caps."""
    seen = get(db, pid, user_id)
    if pair:
        locking.lock_pair(db, seen.pair_key)
    p = lock(db, pid)
    if p is None:
        raise NotFound("this score was not found")
    return p, admin_side(db, p, user_id)


def is_overdue(p: ScoreProposal) -> bool:
    from .view import aware

    at = aware(p.expires_at)
    return at is not None and at <= utcnow()


def _require_open(p: ScoreProposal) -> None:
    if p.status != "open":
        raise Conflict("session not open")
    if is_overdue(p):
        raise Conflict("this score ran out of time")
