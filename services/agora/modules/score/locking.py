"""Row and pair locks. A run holds its proposal's row for as long as the program works, so anybody else who wants to
change it gets a plain answer after a few seconds instead of a request (and a server thread) that hangs for minutes."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from agora.core.errors import Conflict

WAIT_MS = 5000
BUSY = "something is in progress here right now, such as a run; try again in a moment"


@contextmanager
def limited_wait(db: Session) -> Iterator[None]:
    """Locks taken inside wait at most WAIT_MS (Postgres; SQLite has no row locks)."""
    if db.get_bind().dialect.name != "postgresql":
        yield
        return
    try:
        with db.begin_nested():
            db.execute(text(f"SET LOCAL lock_timeout = {int(WAIT_MS)}"))
            yield
            db.execute(text("SET LOCAL lock_timeout TO DEFAULT"))
    except OperationalError as exc:
        if getattr(exc.orig, "sqlstate", None) == "55P03":  # lock_not_available
            raise Conflict(BUSY) from exc
        raise


def lock_pair(db: Session, key: str) -> None:
    """One approval or run at a time for two groups, taken BEFORE any row lock, so two of them can never wait for each
    other in a circle and the caps are counted exactly."""
    if db.get_bind().dialect.name == "postgresql":
        with limited_wait(db):
            db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"score.pair:{key}"})
