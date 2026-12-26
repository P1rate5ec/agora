"""Real concurrency (two database sessions). Needs AGORA_TEST_DATABASE_URL (Postgres); skipped on SQLite."""
import os
import threading

import pytest

import agora.modules.rulebooks.handlers  # noqa: F401
from agora.core.db import session_factory
from agora.core.groups import create_group
from agora.modules.rulebooks import votes
from agora.modules.rulebooks.models import Rulebook

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def test_two_proposals_at_once_leave_one_pending(db, make_user):
    a, b = make_user(), make_user()
    g = create_group(db, "Lab", a.id, [b.id])
    db.commit()
    gid, results, start = g.id, [], threading.Barrier(2)

    def run(uid):
        with session_factory()() as s:
            start.wait()
            try:
                votes.propose(s, gid, uid, "equal", None)
                s.commit()
                results.append("ok")
            except Exception as exc:  # noqa: BLE001
                results.append(type(exc).__name__)

    threads = [threading.Thread(target=run, args=(u,)) for u in (a.id, b.id)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(results) == ["Conflict", "ok"]
    assert db.query(Rulebook).filter_by(group_id=gid, status="proposed").count() == 1
