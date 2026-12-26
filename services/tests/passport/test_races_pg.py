"""Real races on Postgres (skipped without AGORA_TEST_DATABASE_URL)."""
from __future__ import annotations

import os
import threading

import pytest

from agora.core import db as core_db
from agora.modules.agents.models import Approval
from agora.modules.passport import allowance, api, approvals, service, terms
from agora.modules.passport.models import Allowance, PassportPrefs, SpendRecord, StandingTerms

from .helpers import mkagent

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"), reason="needs Postgres")
N = 6


def race(work, n: int = N) -> list:
    barrier, out, lock = threading.Barrier(n), [], threading.Lock()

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

    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


@pytest.fixture
def agent(client, make_user):
    o = make_user()
    return o.id, mkagent(client, o)["id"]


def limits(s, agent, n=300):
    return allowance.set_allowance(s, agent[0], agent[1], per_tx_minor=100, per_day_minor=n, per_month_minor=n, purposes=["data"], currency="USD")


def test_racing_spends_stop_exactly_at_the_limit(db, agent):
    limits(db, agent)
    db.commit()
    out = race(lambda s, i: api.authorize_spend(s, agent[1], 100, "data", "c"))
    assert sorted(r["allowed"] for r in out) == [False] * 3 + [True] * 3, out
    assert db.query(SpendRecord).count() == 3
    # the three that did not fit are the same payment: one request to the owner
    assert db.query(Approval).count() == 1


def test_no_allowance_row_still_makes_one_request(db, agent):
    out = race(lambda s, i: api.authorize_spend(s, agent[1], 100, "data", "c"))
    assert len({r["approval_id"] for r in out}) == 1


def test_one_approval_pays_once(db, agent):
    ap = api.authorize_spend(db, agent[1], 900, "data", "c")["approval_id"]
    approvals.decide(db, agent[0], ap, True)
    db.commit()
    out = race(lambda s, i: api.authorize_spend(s, agent[1], 900, "data", "c", ap if i % 2 else None))
    assert sum(r["allowed"] for r in out) == 1, out


def test_take_back_or_spend_never_both(db, agent):
    for amount in range(900, 906):
        ap = api.authorize_spend(db, agent[1], amount, "data", "c")["approval_id"]
        approvals.decide(db, agent[0], ap, True)
        db.commit()

        def work(s, i, ap=ap, amount=amount):
            return approvals.take_back(s, agent[0], ap)["state"] if i else api.authorize_spend(s, agent[1], amount, "data", "c", ap)["allowed"]

        out = race(work, 2)
        assert (True in out) != ("declined" in out), out


def test_first_save_races_do_not_crash(db, agent):
    for work in (lambda s, i: limits(s, agent, 300 + i).id, lambda s, i: service.withdraw(s, *agent)["state"],
                 lambda s, i: terms.publish(s, agent[0], "user", agent[0], [{"request_type": f"x{i}"}])["subject_id"]):
        out = race(work)
        assert not [r for r in out if isinstance(r, Exception)] and len(set(out)) == 1, out
    assert db.query(Allowance).count() == db.query(PassportPrefs).count() == db.query(StandingTerms).count() == 1


def test_release_race_gives_back_once(db, agent):
    limits(db, agent)
    sid = api.authorize_spend(db, agent[1], 100, "data", "c")["spend_id"]
    db.commit()
    assert sum(race(lambda s, i: api.release_spend(s, sid))) == 1


def test_amounts_above_32_bits_fit(db, agent):
    allowance.set_allowance(db, *agent, per_tx_minor=10**10, per_day_minor=10**10, per_month_minor=10**10, purposes=["data"], currency="USD")
    assert api.authorize_spend(db, agent[1], 5 * 10**9, "data", "c")["allowed"]
    ap = api.authorize_spend(db, agent[1], 10**12, "data", "c")["approval_id"]
    approvals.decide(db, agent[0], ap, True)
    assert api.authorize_spend(db, agent[1], 10**12, "data", "c")["allowed"]
