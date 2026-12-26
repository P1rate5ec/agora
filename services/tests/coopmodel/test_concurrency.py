"""Two people at the same moment. Needs real row locks: runs only with AGORA_TEST_DATABASE_URL=postgresql+psycopg://..."""
from __future__ import annotations

import os
import threading
from datetime import timedelta

import pytest

from agora.core import db as core_db
from agora.modules.coopmodel import data, exits, rounds, service
from agora.modules.coopmodel.models import CMContribution, CMDecision, CMMember, CMModelVersion, CMRound
from agora.modules.governance import service as govsvc
from tests.coopmodel.conftest import sha

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres (row locks)")


def together(*calls):
    """Run each call in its own transaction, started at the same time. Returns "ok" or the error's class name."""
    gate, out = threading.Barrier(len(calls)), [""] * len(calls)

    def run(i, call):
        s = core_db.session_factory()()
        try:
            gate.wait(10)
            call(s)
            s.commit()
            out[i] = "ok"
        except Exception as exc:  # noqa: BLE001
            s.rollback()
            out[i] = type(exc).__name__
        finally:
            s.close()

    ts = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    return sorted(out)


@pytest.fixture
def ids(coop):
    """Plain ids: the threads must not touch objects of the test's own session."""
    return [u.id for u in coop.users], [g.id for g in coop.groups]


def test_double_application(coop, db, ids):
    coop.found()
    (users, labs), cid = ids, coop.id
    db.commit()
    call = lambda s: service.apply(s, users[1], cid, labs[1])
    assert together(call, call) == ["Conflict", "ok"]
    assert db.query(CMMember).filter_by(group_id=labs[1]).count() == 1


def test_the_same_file_twice_and_a_vote_twice(pool, db, ids):
    (users, labs), cid = ids, pool.id
    add = lambda i: lambda s: data.add_contribution(s, users[i], cid, labs[i], "n", {"rights": "r"}, sha("new"), 1)
    assert together(add(0), add(1)) == ["Conflict", "ok"]
    ask = lambda i: lambda s: service.propose(s, users[i], cid, "start_round", {})
    assert together(ask(0), ask(1), ask(2)) == ["Conflict", "Conflict", "ok"]
    assert db.query(CMDecision).filter_by(coop_id=cid, status="open").count() == 1


def test_a_vote_closed_by_two_workers_starts_one_round(pool, db, ids):
    (users, _labs), cid = ids, pool.id
    p = pool.propose(0, "start_round")
    for u in users[:2]:
        govsvc.cast_vote(db, p["id"], u, "yes")
    due = govsvc.get_proposal(db, p["id"]).closes_at + timedelta(seconds=1)
    db.commit()
    together(lambda s: govsvc.close_due_votes(s, due), lambda s: govsvc.close_due_votes(s, due))
    assert db.query(CMRound).filter_by(coop_id=cid).count() == 1


def test_two_groups_confirm_or_send_back_at_once(pool, db, ids):
    (users, _labs), cid = ids, pool.id
    rid = pool.round()
    pool.post(0, f"/rounds/{rid}/complete", {"model_sha256": sha("m"), "note": "n"}, 201)
    ok = lambda i: lambda s: rounds.confirm(s, users[i], rid, sha("m"))
    assert together(ok(1), ok(2), lambda s: rounds.reopen(s, users[2], rid, "no")).count("ok") == 1
    db.expire_all()
    done = db.get(CMRound, rid).status == "done"
    assert db.query(CMModelVersion).filter_by(coop_id=cid).count() == (1 if done else 0)


def test_leaving_while_a_result_is_confirmed_keeps_the_sum(pool, db, ids):
    (users, labs), cid = ids, pool.id
    rid = pool.round()
    pool.post(0, f"/rounds/{rid}/complete", {"model_sha256": sha("m"), "note": "n"}, 201)
    out = together(lambda s: exits.leave(s, users[2], cid, labs[2]),
                   lambda s: rounds.confirm(s, users[1], rid, sha("m")))
    assert out == ["ok", "ok"]
    db.expire_all()
    v = db.query(CMModelVersion).filter_by(coop_id=cid).one()
    assert v.shares == {labs[0]: 5000, labs[1]: 5000}


def test_two_groups_leaving_at_once(pool, db, ids):
    (users, labs), cid = ids, pool.id
    out = together(*(lambda s, i=i: exits.leave(s, users[i], cid, labs[i]) for i in (0, 1, 2)))
    assert out == ["ok", "ok", "ok"]
    db.expire_all()
    assert service.get_coop(db, cid).status == "closed"
    assert db.query(CMContribution).filter_by(coop_id=cid, status="active").count() == 0
