"""Harness helper for web/e2e/hidden-features.live.mjs (scripts/live_hidden.sh): runs what only time or an operator
does outside the browser, on the walk's throwaway database.

  person <id>       somebody who signs in for the first time (a developer token names an account that must exist)
  job <name>        run one periodic job now, as the worker does (its interval is ignored); prints its status
  sql <statement>   one statement (to move a stored date into the past); prints the rows as JSON

Refuses anything but a local, non-production database.
"""
from __future__ import annotations

import json
import sys
from urllib.parse import urlsplit

from sqlalchemy import text, update

from agora.core.config import get_settings
from agora.core.db import session_factory
from agora.core.ids import utcnow


def person(user_id: str) -> str:
    from agora.core import events
    from agora.core.models import User

    with session_factory()() as db:
        if db.get(User, user_id) is None:
            db.add(User(id=user_id, keycloak_sub=f"live-{user_id}", status="pending"))
            db.flush()
            events.publish(db, "user.created", {"user_id": user_id})
        db.commit()
    return "ok"


def job(name: str) -> str:
    from agora.core.models import JobRun
    from agora.jobs import all_jobs
    from agora.worker import run_job

    todo = [j for j in all_jobs() if j.name == name]
    if not todo:
        raise SystemExit(f"no such job: {name}")
    with session_factory()() as db:
        db.execute(update(JobRun).where(JobRun.name == name).values(last_started_at=None))
        db.commit()
    return run_job(todo[0], utcnow(), "live-hidden-helper")


def sql(statement: str) -> str:
    with session_factory()() as db:
        res = db.execute(text(statement))
        rows = [list(r) for r in res] if res.returns_rows else [res.rowcount]
        db.commit()
    return json.dumps(rows, default=str)


def main(argv: list[str]) -> None:
    s = get_settings()
    if s.is_production or urlsplit(s.database_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit("only for the local throwaway database of scripts/live_hidden.sh")
    if len(argv) != 2 or argv[0] not in ("person", "job", "sql"):
        raise SystemExit(__doc__)
    print({"person": person, "job": job, "sql": sql}[argv[0]](argv[1]))


if __name__ == "__main__":
    main(sys.argv[1:])
