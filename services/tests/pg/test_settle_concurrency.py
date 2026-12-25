"""Postgres races for Settle It and Tickles: two signatures, two runner answers, and simultaneous votes must not lose
an update. Real threads, separate sessions, a barrier to start them together, setup committed first."""
from __future__ import annotations

import os
import threading

import pytest
from sqlalchemy import select

from agora.core import db as core_db
from agora.core import groups
from agora.modules.settleit import common as c
from agora.modules.settleit import negotiate, runner
from agora.modules.settleit.models import SIDispute
from agora.modules.tickles import service as tickles
from agora.modules.tickles.models import TickleCanon, TickleProposal

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
CLAIM = {"claim": "c", "would_change_mind": "w", "prediction": "p"}


def _race(works: list) -> list:
    barrier, out, lock = threading.Barrier(len(works)), [], threading.Lock()

    def run(work) -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            res = work(s)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            res = exc
        finally:
            s.close()
        with lock:
            out.append(res)

    threads = [threading.Thread(target=run, args=(w,)) for w in works]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _dispute(db, make_user):
    a, b = make_user("Ann"), make_user("Ben")
    d = negotiate.create(db, a.id, b.id, "a topic to test", "none", "")
    negotiate.respond_invite(db, d, b.id, True)
    for u in (a, b):
        negotiate.set_claim(db, d, u.id, CLAIM)
    negotiate.propose_test(db, d, a.id, "run the assay twice", {"one": "x", "two": "y"}, "neither way")
    db.commit()
    return d.id, a.id, b.id


@pytest.mark.parametrize("attempt", range(3))
def test_both_signing_at_once_seals(db, make_user, attempt):
    did, a, b = _dispute(db, make_user)
    out = _race([lambda s, u=u: negotiate.sign(s, c.load(s, did, u, lock=True), u, 1).id for u in (a, b)])
    assert not [r for r in out if isinstance(r, Exception)], out
    db.expire_all()
    assert db.get(SIDispute, did).status == "sealed"


@pytest.mark.parametrize("attempt", range(3))
def test_both_approving_one_of_them_as_runner_starts_it(db, make_user, attempt):
    did, a, b = _dispute(db, make_user)
    for u in (a, b):
        negotiate.sign(db, c.load(db, did, u, lock=True), u, 1)
    db.commit()
    out = _race([lambda s, u=u: runner.propose(s, c.load(s, did, u, lock=True), u, a, None).id for u in (a, b)])
    assert not [r for r in out if isinstance(r, Exception)], out
    db.expire_all()
    assert db.get(SIDispute, did).status == "running"


@pytest.mark.parametrize("attempt", range(3))
def test_simultaneous_votes_count_once_and_keep_canon_order(db, make_user, attempt):
    people = [make_user(f"P{i}") for i in range(4)]
    g = groups.create_group(db, "Racers", people[0].id, [p.id for p in people[1:]])
    t = tickles.create_tickle(db, people[0].id, g.id, "What if", "", "hypothetical", "private")
    one = tickles.propose(db, t.id, people[0].id, "one")
    two = tickles.propose(db, t.id, people[1].id, "two")
    db.commit()
    works = [lambda s, pid=pid, uid=u.id: tickles.vote(s, pid, uid, "yes").status
             for pid in (one.id, two.id) for u in people[:2]]
    out = _race(works)
    assert not [r for r in out if isinstance(r, Exception)], out
    db.expire_all()
    canon = db.execute(select(TickleCanon).where(TickleCanon.tickle_id == t.id).order_by(TickleCanon.position)).scalars().all()
    assert [e.position for e in canon] == [1, 2]
    assert {p.status for p in db.execute(select(TickleProposal)).scalars()} == {"accepted"}


def test_the_same_member_voting_twice_at_once_is_one_vote(db, make_user):
    people = [make_user(f"Q{i}") for i in range(6)]
    g = groups.create_group(db, "Twice", people[0].id, [p.id for p in people[1:]])
    t = tickles.create_tickle(db, people[0].id, g.id, "What if", "", "hypothetical", "private")
    p = tickles.propose(db, t.id, people[0].id, "one")
    db.commit()
    uid = people[1].id
    out = _race([lambda s: tickles.vote(s, p.id, uid, "yes").status for _ in range(4)])
    assert out == ["open"] * 4, out
    assert tickles.counts(db, db.get(TickleProposal, p.id), [uid]) == (1, 0)
