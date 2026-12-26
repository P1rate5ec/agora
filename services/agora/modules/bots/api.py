"""Functions other modules (and the job runner) may call."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from . import deliveries as _deliveries
from . import lifecycle as _lifecycle
from . import service
from .builtin.skillswap import reputation


def run_due_ticks(db: Session, now: datetime | None = None) -> int:
    return service.run_due_ticks(db, now)


def bot_directory(db: Session) -> list[dict[str, Any]]:
    return service.directory(db)


def teach_back_reputation(db: Session, user_id: str, group_id: str | None = None) -> int:
    """Number of completed teach-backs where `user_id` was the teacher."""
    return reputation(db, group_id, user_id)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """This module's data about the member (GDPR export); also answers while the module is switched off."""
    return _lifecycle.export_user(db, user_id)


PERIODIC_JOBS = [("bots.retry_deliveries", _deliveries.retry_due, 60), ("bots.purge", _deliveries.purge, 3600)]
