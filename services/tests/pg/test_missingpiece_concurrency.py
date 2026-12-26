"""Postgres races in Missing Piece and Pilot Match: weekly budgets, one answer per person, one agreement per invite."""
from __future__ import annotations

import os
import threading

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from agora.core import db as core_db
from agora.core import groups
from agora.core.models import EventLog, User
from agora.modules.missingpiece import contact, replicate, service
from agora.modules.missingpiece.models import MPPing, MPRequest, ReplicationChallenge, ReplicationResult
from agora.modules.pilotmatch import matching
from agora.modules.pilotmatch import service as pilots
from agora.modules.pilotmatch.models import PMInvite, PMOptIn, PMPilot

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
N = 6


def _race(work) -> list:
    barrier, out, lock = threading.Barrier(N), [], threading.Lock()

    def run(i: int) -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            res = work(s, i)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            res = exc
        finally:
            s.close()
        with lock:
            out.append(res)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _people(db, n: int) -> list[str]:
    users = [User(display_name=f"P{i}", adult_confirmed=True, status="active") for i in range(n)]
    db.add_all(users)
    db.commit()
    return [u.id for u in users]


def _codes(out: list) -> list[int]:
    return sorted(r.status_code for r in out if isinstance(r, HTTPException))


def test_parallel_requests_share_one_weekly_budget(db, monkeypatch):
    target, *authors = _people(db, N + 1)
    monkeypatch.setattr(service, "search_people", lambda *_a, **_k: [{"user_id": target, "score": 1.0, "why": "fits"}])
    out = _race(lambda s, i: service.create_request(s, authors[i], f"r{i}").id)
    assert not [r for r in out if isinstance(r, Exception)], out
    assert contact.pings_this_week(db, target) == contact.WEEKLY_PING_CAP


def test_double_submit_makes_one_request(db, monkeypatch):
    (author,) = _people(db, 1)
    monkeypatch.setattr(service, "search_people", lambda *_a, **_k: [])
    assert _codes(_race(lambda s, _i: service.create_request(s, author, "Same").id)) == [409] * (N - 1)


def test_parallel_offers_from_the_board_are_one_offer_and_one_notice(db):
    author, reader = _people(db, 2)
    req = MPRequest(author_id=author, title="Help", visibility="board")
    db.add(req)
    db.commit()
    rid = req.id
    out = _race(lambda s, _i: service.respond(s, rid, reader, "help").status)
    assert not [r for r in out if isinstance(r, Exception) and not isinstance(r, HTTPException)], out
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(MPPing).where(MPPing.request_id == rid)) == 1
    kinds = [e.payload["kind"] for e in db.scalars(select(EventLog).where(EventLog.type == "notify"))]
    assert kinds.count("missingpiece.helper") == 1


def test_one_replication_report_per_person(db):
    owner, reporter = _people(db, 2)
    c = ReplicationChallenge(subject_kind="paper", subject_id="x", owner_id=owner, title="T")
    db.add(c)
    db.commit()
    cid = c.id
    assert _codes(_race(lambda s, _i: replicate.submit_result(s, cid, reporter, "replicated").id)) == [409] * (N - 1)
    assert db.scalar(select(func.count()).select_from(ReplicationResult)) == 1


def test_pilot_is_accepted_once_and_the_monthly_cap_holds(db, monkeypatch):
    admin, *makers = _people(db, N + 1)
    monkeypatch.setattr(matching, "_people_boost", lambda *_: {})
    g = groups.create_group(db, "Cryo lab", admin, description="cryo microscopy")
    db.add(PMOptIn(group_id=g.id, set_by=admin, monthly_cap=2))
    rows = [PMPilot(maker_id=m, title="cryo microscopy tool", tool_description="cryo", target_labs=1, status="draft") for m in makers]
    db.add_all(rows)
    db.commit()
    ids = [p.id for p in rows]
    out = _race(lambda s, i: len(pilots.open_pilot(s, pilots.get_pilot(s, ids[i], lock=True))))
    assert sorted(out) == [0] * (N - 2) + [1, 1], out
    iid = db.scalars(select(PMInvite.id)).first()
    db.commit()
    assert _codes(_race(lambda s, _i: pilots.accept(s, admin, iid, True).id)) == [409] * (N - 1)
