"""Small helpers shared by this module's files: the flag, locks, history, notices, text checks, other modules."""
from __future__ import annotations

import logging
import os
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow

from .models import IwvDeposit

log = logging.getLogger("agora.ifwevanish")
HISTORY_MAX = 200
KIND = "ifwevanish"


def enabled() -> bool:
    return os.environ.get("AGORA_FLAG_IFWEVANISH", "0") == "1"


def aware(dt: datetime | None) -> datetime | None:
    return None if dt is None else (dt if dt.tzinfo else dt.replace(tzinfo=UTC))


def seal() -> Any:
    from agora.modules.seal import api

    return api


def vault() -> Any:
    from agora.modules.vault import api

    return api


def locked(db: Session, deposit_id: str) -> IwvDeposit:
    """The deposit, row-locked and read fresh: every change to a deposit goes through here, so a "we are still here"
    and a release approval that arrive together are handled one after the other."""
    db.flush()
    d = db.execute(select(IwvDeposit).where(IwvDeposit.id == deposit_id).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    if d is None:
        raise NotFound("deposit not found")
    return d


def record(d: IwvDeposit, action: str, by: str | None, **data: Any) -> None:
    """Append to the deposit's history. Repeated check-ins by one person are kept as one line with the latest time."""
    past = list(d.history or [])
    if action == "heartbeat" and past and past[-1].get("action") == action and past[-1].get("by") == by:
        past.pop()
    past.append({"action": action, "by": by, "at": utcnow().isoformat(), **data})
    d.history = past[-HISTORY_MAX:]


def check_text(*texts: str | None) -> None:
    from agora.modules.moderation import api as moderation

    for t in texts:
        if t:
            allowed, reasons = moderation.check_text(t)
            if not allowed:
                from agora.modules.moderation.api import plain_reasons

                raise BadRequest("text not allowed: " + plain_reasons(reasons))


def day_words(dt: datetime) -> str:
    return f"{dt:%b} {dt.day}, {dt.year}"


def emit(db: Session, d: IwvDeposit, fact: str) -> None:
    events.publish(db, f"ifwevanish.{fact}", {"deposit_id": d.id, "company_id": d.company_id, "state": d.state})


def _notify_failures() -> int:
    return sum(n for key, n in events.handler_failures.items() if key.startswith("notify:"))


def tell(db: Session, d: IwvDeposit, user_ids: Any, title: str, body: str = "", kind: str = KIND) -> int:
    """Notify people about a deposit; returns how many notices were really stored. A failed notice is logged and
    counted, never hidden: the watcher does not move towards a release on a warning nobody received."""
    from agora.core.notify import notify

    sent = 0
    for uid in dict.fromkeys(u for u in user_ids if u and u != "deleted"):
        before = _notify_failures()
        try:
            with db.begin_nested():
                notify(db, uid, kind, title, body or d.title,
                       {"deposit_id": d.id, "link": f"/if-we-vanish?deposit={d.id}"})
        except Exception as exc:  # noqa: BLE001 - one person's failed notice must not stop the others
            log.error("notice for deposit %s failed (%s)", d.id, type(exc).__name__)
            continue
        if _notify_failures() == before:
            sent += 1
        else:
            log.error("notice for deposit %s was not stored", d.id)
    return sent
