"""Event subscriptions."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api
from . import deposits as _deposits  # noqa: F401 - registers its side effects also where no routes are loaded (worker)


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("user_id"):
        api.delete_user_data(db, str(payload["user_id"]))
