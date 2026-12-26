"""Export, deletion, loss of standing and retention."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.ids import utcnow
from agora.jobs import commit_point

from . import cards, service
from .models import DataCard, DataHit, DataRequest, DataSearch

KEEP_SEARCHES = timedelta(days=30)
BATCH = 500


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    mine = db.execute(select(DataCard).where(DataCard.created_by == user_id)).scalars()
    searches = db.execute(select(DataSearch).where(DataSearch.searcher_id == user_id)).scalars()
    requests = db.execute(select(DataRequest).where(DataRequest.searcher_id == user_id)).scalars()
    decided = db.execute(select(DataRequest).where(DataRequest.decided_by == user_id)).scalars()
    return {
        "cards_added": [cards.card_out(db, c) for c in mine],
        "searches": [{"query": s.query, "at": s.created_at.isoformat() if s.created_at else None} for s in searches],
        "requests": [service.searcher_view(db, r) for r in requests],
        "decisions": [{"request_id": r.id, "group_id": r.group_id, "status": r.status} for r in decided],
    }


def _close_pending(db: Session, *where) -> None:
    db.execute(update(DataRequest).where(DataRequest.status == "pending", *where).values(status="closed"))


def withdraw_user(db: Session, user_id: str) -> None:
    """Banned or deactivated: their waiting requests stop reaching anyone."""
    _close_pending(db, DataRequest.searcher_id == user_id)


def retire_group(db: Session, group_id: str) -> None:
    db.execute(update(DataCard).where(DataCard.group_id == group_id).values(active=False))
    _close_pending(db, DataRequest.group_id == group_id)


def retire_if_empty(db: Session, group_id: str) -> None:
    if not core_groups.member_ids(db, group_id, humans_only=True):
        retire_group(db, group_id)


def delete_user_data(db: Session, user_id: str) -> None:
    """Their searches and requests go. Cards stay the group's (without their name) while anyone is left in it."""
    db.execute(delete(DataRequest).where(DataRequest.searcher_id == user_id))
    db.execute(delete(DataHit).where(DataHit.searcher_id == user_id))
    db.execute(delete(DataSearch).where(DataSearch.searcher_id == user_id))
    db.execute(update(DataRequest).where(DataRequest.decided_by == user_id).values(decided_by=None))
    groups = set(db.execute(select(DataCard.group_id).where(DataCard.created_by == user_id)).scalars())
    db.execute(update(DataCard).where(DataCard.created_by == user_id).values(created_by=""))
    for gid in groups:
        if not set(core_groups.member_ids(db, gid, humans_only=True)) - {user_id}:
            retire_group(db, gid)
    db.flush()


def expire_and_purge(db: Session, now: datetime | None = None) -> int:
    """Daily: unanswered requests end as "no answer"; ALL old search text and result handles are dropped (in batches,
    committed as it goes); cards whose vector is out of date are embedded again."""
    now = now or utcnow()
    done = 0
    while late := db.execute(select(DataRequest.id).where(
            DataRequest.status == "pending", DataRequest.created_at < now - timedelta(days=service.ANSWER_DAYS))
            .limit(BATCH)).scalars().all():
        db.execute(update(DataRequest).where(DataRequest.id.in_(late)).values(status="expired"))
        done += len(late)
        commit_point(db)
    while old := db.execute(select(DataSearch.id).where(DataSearch.created_at < now - KEEP_SEARCHES)
                            .limit(BATCH)).scalars().all():
        db.execute(delete(DataHit).where(DataHit.search_id.in_(old)))
        db.execute(delete(DataSearch).where(DataSearch.id.in_(old)))
        done += len(old)
        commit_point(db)
    while made := cards.refresh_vectors(db, BATCH):
        done += made
        commit_point(db)
    return done


def stats(db: Session) -> dict[str, Any]:
    """Counts only: do searches lead to conversations? Never ids or content."""
    since = utcnow() - timedelta(days=30)

    def count(model, *where) -> int:
        return db.execute(select(func.count()).select_from(model).where(*where)).scalar_one()

    by_state = dict(db.execute(select(DataRequest.status, func.count()).where(
        DataRequest.created_at >= since, DataRequest.quiet.is_(False)).group_by(DataRequest.status)).all())
    return {"days": 30, "listed_datasets": count(DataCard, DataCard.active.is_(True)),
            "searches": count(DataSearch, DataSearch.created_at >= since),
            "requests": sum(by_state.values()), "by_state": by_state, "agreed": by_state.get("revealed", 0)}
