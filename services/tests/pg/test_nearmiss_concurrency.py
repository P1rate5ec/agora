"""Postgres races for Near-Miss: one team answering the same test several times at once."""
from __future__ import annotations

import os
import threading
from datetime import timedelta

import pytest

from agora.core import db as core_db
from agora.core import groups as cg
from agora.core.ids import utcnow
from agora.modules.nearmiss import api, release, service
from agora.modules.nearmiss.models import NMResult

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
N = 6


def test_one_result_per_team_when_members_answer_together(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_NEARMISS_REQUIRE_VERIFIED", "0")
    users = [make_user(f"u{i}") for i in range(3)]
    teams = [cg.create_group(db, f"T{i}", u.id).id for i, u in enumerate(users)]
    data = {"title": "t", "asked": "a", "did_wrong": "w", "severity": "low", "audience": {"kind": "all_verified"},
            "test": {"must_not_contain": ["marker"]}, "checklist": dict.fromkeys(service.CHECKLIST, True)}
    ids = []
    for user, gid in zip(users, teams, strict=True):
        ready = service.prepare(db, user.id, gid, data)
        ids.append(service.file_report(db, user.id, gid, {**data, "digest": ready["digest"]})[0].id)
    db.commit()
    api.release_due(db, utcnow() + timedelta(days=2))
    db.commit()
    barrier, errors = threading.Barrier(N), []

    def answer() -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            release.report_result(s, users[1].id, teams[1], ids[0], True)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - asserted on
            errors.append(exc)
        finally:
            s.close()

    threads = [threading.Thread(target=answer) for _ in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert db.query(NMResult).count() == 1
