"""Functions other modules may call. None of them can return message content: the server never has it."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import service


def has_secure_device(db: Session, user_id: str) -> bool:
    return bool(service.live_devices(db, user_id))


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """Public keys, device history and groups; messages are only counted (see lifecycle.export_user_data)."""
    return service.export_user_data(db, user_id)


PERIODIC_JOBS = [("securemsg.purge_expired", service.purge_expired, 3600)]
