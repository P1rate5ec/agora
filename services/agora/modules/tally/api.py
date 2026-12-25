"""Functions other modules may call."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from . import lifecycle, releases, service


def ask_question(db: Session, asker_id: str, text: str, tags: list[str] | None = None, k: int = service.DEFAULT_K,
                 wording_ok: bool = False) -> str:
    """Ask relevant groups anonymously. Returns the question id. Raises 409 when the text seems to name a paper, a
    person or a lab, unless the member has seen that warning (`wording_ok`)."""
    return service.ask(db, asker_id, text, tags or [], k, wording_ok).id


def tally_for(db: Session, question_id: str, asker_id: str) -> dict[str, Any]:
    """The no-names tally as last released. 404 unless `asker_id` asked it."""
    return service.question_view(db, question_id, asker_id)


def tick(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Worker job: send out new questions, make the daily tallies, end old questions."""
    return releases.tick(db, now)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return lifecycle.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    lifecycle.delete_user_data(db, user_id)


def purge_expired(db: Session, now: datetime | None = None) -> int:
    """Worker job, also while the module is off (core.release.ALWAYS_JOBS): end questions whose time is up and delete
    their raw answers, and clear old inbox rows."""
    return releases.purge_expired(db, now)


PERIODIC_JOBS = [("tally.tick", tick, 60), ("tally.purge_expired", purge_expired, 3600)]
