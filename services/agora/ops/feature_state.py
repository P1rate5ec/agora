"""What the database says about switching a module on: missing migrations, what waited while it was off, old rows and old
notifications. Read-only (`agora.ops.feature`)."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from agora.core import release_resume
from agora.core.db import session_factory
from agora.core.ids import utcnow
from agora.core.models import JobRun

from . import feature_facts as facts

if TYPE_CHECKING:
    from .feature import Report


def _script_heads() -> set[str] | None:
    """The newest migration in the code, or None when the migrations are not here."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    import agora

    for root in (Path.cwd(), Path(agora.__file__).resolve().parents[1]):
        if (root / "migrations" / "env.py").is_file():
            cfg = Config()
            cfg.set_main_option("script_location", str(root / "migrations"))
            return set(ScriptDirectory.from_config(cfg).get_heads())
    return None


def migration_problem(db: Session) -> str:
    from alembic.runtime.migration import MigrationContext

    want = _script_heads()
    if want is None:
        return "cannot tell whether the database is up to date (the migrations are not on this machine)"
    have = set(MigrationContext.configure(db.connection()).get_current_heads())
    return "" if have == want else "the database is not up to date: run the migrations first (update.sh does)"


def check(rep: Report, money: bool) -> None:
    db = session_factory()()
    try:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET TRANSACTION READ ONLY"))
        if problem := migration_problem(db):
            rep.blocks.append(problem)
        _look(db, rep, money)
    except SQLAlchemyError as exc:
        rep.blocks.append(f"the database could not be read ({type(exc).__name__})")
    finally:
        db.rollback()
        db.close()


def _look(db: Session, rep: Report, money: bool) -> None:
    now = utcnow()
    row = db.get(JobRun, release_resume.PREFIX + rep.module)
    if row is not None and row.last_status == "off" and row.last_finished_at is not None:
        since = release_resume.aware(row.last_finished_at)
        rep.effects.append(f"off since {since:%Y-%m-%d} as far as the worker saw it; its jobs start quietly (no push or e-mail in their first run)")
    _held(db, rep, now, money)
    filled = [(t.name, n) for t in facts.tables(rep.module) if (n := db.scalar(select(func.count()).select_from(t)) or 0)]
    if filled:
        rep.effects.append(f"data from before that its jobs will look at: {sum(n for _, n in filled)} rows ("
                           + ", ".join(f"{name} {n}" for name, n in filled) + ")")
    from agora.modules.notifications import api as notifications

    old = notifications.unread_of_module(db, rep.module)
    if old:
        rep.effects.append(f"{old} old unread notifications come back to members' lists, marked as read")


def _held(db: Session, rep: Report, now: Any, money: bool) -> None:
    held = release_resume.held_rows(db, rep.module)
    if not held:
        return
    if money:
        rep.blocks.append(f"{len(held)} money actions wait and would go out at once: settle each by hand first "
                          "(python -m agora.ops.money_inventory)")
        return
    late = now - release_resume.LATE
    old = [r for r in held if release_resume.aware(r.created_at) < late]
    drop = Counter(r.kind for r in old if release_resume.late_choice(rep.module, r.kind) == "drop")
    go = Counter(r.kind for r in held) - drop
    if go:
        rep.effects.append("waiting work that goes out at once: " + ", ".join(f"{n} x {k}" for k, n in sorted(go.items())))
    if drop:
        rep.effects.append(f"waiting work older than {release_resume.LATE // timedelta(hours=1)} hours that is dropped: "
                           + ", ".join(f"{n} x {k}" for k, n in sorted(drop.items())))
