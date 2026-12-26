"""AI work that outlives a request: chat replies, pre-screens, room runs.

`start` writes an intent row (core.sideeffects) in the caller's transaction, so nothing runs if that rolls back and a
crash leaves the row for the worker. After the commit the work runs on a small thread pool: neither the member's
request nor the chat engine's webhook waits for the model, and at most WORKERS model jobs run at once per process.
On SQLite (tests, single-user dev: one shared connection) the handler runs inline instead, unless INLINE is False.
Handlers begin with `begin(db)` (commits the row's lease and frees the connection) and turn every AI failure into a
stored or posted message; they raise only when a retry makes sense.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import event as sa_event
from sqlalchemy.orm import Session

from agora.core import sideeffects

log = logging.getLogger("agora.agents.background")

WORKERS = 4
INLINE = True  # only looked at on SQLite
_IDS = "agora_agents_background"
_CORE_PENDING = "agora_sideeffects_pending"  # core.sideeffects' own after-commit list: ours run on the pool instead
_pool: ThreadPoolExecutor | None = None

REPLY = "agents.assistant_reply"
PRESCREEN = "agents.prescreen_run"
ROOM = "agents.room_run"
POST = "agents.deliver"


def _executor() -> ThreadPoolExecutor:
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="agents-ai")
    return _pool


def _inline(db: Session) -> bool:
    return INLINE and db.get_bind().dialect.name == "sqlite"


def start(db: Session, kind: str, payload: dict[str, Any], *, key: str = "") -> None:
    sqlite = db.get_bind().dialect.name == "sqlite"
    if _inline(db):
        sideeffects._handlers[kind](db, payload)
        return
    row_id = sideeffects.enqueue(db, kind, payload, key=key)
    if row_id and not sqlite:
        mine = db.info.get(_CORE_PENDING) or []
        if row_id in mine:
            mine.remove(row_id)
        db.info.setdefault(_IDS, []).append(row_id)


def begin(db: Session) -> None:
    sideeffects.checkpoint(db)


def owns_transaction(db: Session) -> bool:
    """True inside an isolated side-effect run (its own transaction): only there may a handler roll back or commit."""
    return bool(db.info.get(sideeffects.ISOLATED_SESSION))


def _run(bind: Any, ids: list[str]) -> None:
    try:
        with Session(bind=bind, expire_on_commit=False) as s:
            sideeffects.run_pending(s, ids=ids)
            s.commit()
    except Exception:
        log.exception("background AI work failed; the worker will retry")


@sa_event.listens_for(Session, "after_commit")
def _on_commit(session: Session) -> None:
    if session.in_nested_transaction():
        return
    ids = session.info.pop(_IDS, None)
    if ids:
        try:
            _executor().submit(_run, session.get_bind(), ids)
        except RuntimeError:  # shutting down: the worker job runs them
            log.info("background pool is closed; the worker will run %d job(s)", len(ids))


@sa_event.listens_for(Session, "after_soft_rollback")
def _on_rollback(session: Session, previous_transaction: Any) -> None:
    if previous_transaction.parent is None:
        session.info.pop(_IDS, None)
