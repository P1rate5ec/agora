"""Two admins at the same moment. Real row locks exist only on Postgres: set AGORA_TEST_DATABASE_URL."""
import os
import threading

import pytest
from fastapi import HTTPException

from agora.core import db as core_db
from agora.modules.neutralground import api, exports, provider, runs, service
from agora.modules.neutralground.models import ExportRequest, GroundRun, GroundSession
from tests.neutralground.support import two_groups

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL"), reason="needs Postgres row locks")


@pytest.fixture
def ground():
    p = provider.FakeGroundProvider(job=lambda i, c: {"sum.txt": b"3"})
    provider.set_provider(p)
    yield p
    provider.set_provider(None)


def together(*calls) -> list[str]:
    gate, out = threading.Barrier(len(calls)), [""] * len(calls)

    def go(i, fn):
        with core_db.session_factory()() as s:
            gate.wait()
            try:
                out[i] = str(fn(s))
                s.commit()
            except HTTPException as exc:
                s.rollback()
                out[i] = str(exc.status_code)

    ts = [threading.Thread(target=go, args=(i, fn)) for i, fn in enumerate(calls)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    return out


def _room(db, w):
    s = service.open_session(db, w.ga.id, w.gb.id, w.a.id, "race")
    service.accept_session(db, s.id, w.b.id)
    db.commit()
    return s.id


def test_two_signatures_at_once_both_count(db, make_user, ground):
    w = two_groups(db, make_user)
    sid = _room(db, w)
    for _ in range(5):
        eid = exports.request_export(db, sid, w.a.id, "f", "a" * 64, "").id
        db.commit()
        got = together(*(lambda s, u=u, e=eid: exports.sign_export(s, e, u).status for u in (w.a.id, w.b.id)))
        assert sorted(got) == ["pending", "released"]
        assert api.export_is_released(db, eid)


def test_two_admins_of_one_group_sign_once(db, make_user, ground):
    w = two_groups(db, make_user)
    eid = exports.request_export(db, _room(db, w), w.a.id, "f", "a" * 64, "").id
    db.commit()
    got = together(*(lambda s, u=u: exports.sign_export(s, eid, u).status for u in (w.a.id, w.a2.id)))
    assert sorted(got) == ["409", "pending"]


def test_accepting_twice_makes_one_room(db, make_user, ground):
    w = two_groups(db, make_user)
    sid = service.open_session(db, w.ga.id, w.gb.id, w.a.id, "race").id
    db.commit()
    got = together(*(lambda s, u=u: service.accept_session(s, sid, u).status for u in (w.b.id, w.b2.id)))
    assert sorted(got) == ["409", "open"] and len(ground.grounds) == 1


def test_approving_twice_runs_once(db, make_user, ground):
    calls = []
    ground.job = lambda i, c: calls.append(1) or {}
    w = two_groups(db, make_user)
    sid = _room(db, w)
    rid = runs.propose_run(db, sid, w.a.id, program="p", output_files=["o"]).id
    db.commit()
    got = together(*(lambda s, u=u: runs.approve_run(s, rid, u).status for u in (w.b.id, w.b2.id)))
    assert "409" in got and calls == [1]


def test_signing_against_wiping_has_one_winner(db, make_user, ground):
    w = two_groups(db, make_user)
    for _ in range(5):
        sid = _room(db, w)
        eid = exports.request_export(db, sid, w.a.id, "f", "a" * 64, "").id
        exports.sign_export(db, eid, w.a.id)
        db.commit()
        got = together(lambda s, e=eid: exports.sign_export(s, e, w.b.id).status,
                       lambda s, i=sid: service.wipe(s, i, w.a.id).status)
        status = db.get(ExportRequest, eid, populate_existing=True).status
        assert got[1] == "wiped" and (got[0], status) in {("released", "released"), ("409", "voided")}


def test_a_wipe_does_not_wait_for_a_running_program(db, make_user, ground):
    started, wiped = threading.Event(), threading.Event()

    def job(i, c):
        started.set()
        assert wiped.wait(30)
        return {"o": b"1"}

    ground.job = job
    w = two_groups(db, make_user)
    sid = _room(db, w)
    rid = runs.propose_run(db, sid, w.a.id, program="p", output_files=["o"]).id
    db.commit()

    def wipe(s):
        assert started.wait(30)
        out = service.wipe(s, sid, w.a.id).status
        s.commit()
        wiped.set()
        return out

    assert together(lambda s: runs.approve_run(s, rid, w.b.id) and s.commit(), wipe)[1] == "wiped"
    assert db.get(GroundRun, rid, populate_existing=True).info == {"note": "room_closed"}
    assert db.get(GroundSession, sid, populate_existing=True).status == "wiped"
