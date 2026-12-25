"""Payments under real concurrency on Postgres: overdrafts, opposite transfers, one share paid several ways at once,
opening a month twice, refunds racing chargebacks, and seeded random parallel operations with the books checked."""
import json
import os
import random
import threading

import pytest
from sqlalchemy import func, select

from agora.core import groups
from agora.core.db import session_factory
from agora.core.ids import utcnow
from agora.core.models import EventLog
from agora.modules.payments import api, inbox, integrity, ledger, service, splits, staffwork
from agora.modules.payments import checkout as co
from agora.modules.payments.models import Checkout, ContributionRequest, LedgerTransaction
from agora.modules.payments.providers import get_provider

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
THIS = utcnow().strftime("%Y-%m")


def _race(jobs):
    barrier, out = threading.Barrier(len(jobs)), [None] * len(jobs)

    def run(i, fn):
        s = session_factory()()
        try:
            barrier.wait()
            out[i] = fn(s)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted
            s.rollback()
            out[i] = exc
        finally:
            s.close()

    threads = [threading.Thread(target=run, args=job) for job in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert not any(t.is_alive() for t in threads)
    return out


def _bal(w):
    with session_factory()() as s:
        return ledger.balance(s, w)


def _sound():
    with session_factory()() as s:
        out = integrity.check(s)
        assert out["ok"], out


def _wallet(db, owner, funded=0, kind="user"):
    w = ledger.get_or_create(db, kind, owner).id
    if funded:
        ledger.credit(db, w, funded, "seed", f"seed-{owner}")
    db.commit()
    return w


def _event(s, c, kind, eid, amount=None, **extra):
    raw = json.dumps({"id": eid, "kind": kind, "checkout_id": c["checkout_id"], "currency": c["currency"],
                      "amount_minor": amount, **extra}).encode()
    row = inbox.store(s, "fake", raw, {"x-fake-signature": get_provider("fake").sign(raw)})
    s.commit()
    return inbox.process(s, row.id).status


def test_different_spends_never_overdraw(db):
    w, other = _wallet(db, "a", 1000), _wallet(db, "b")
    jobs = [lambda s, i=i: api.charge_wallet(s, w, 300, "bill", f"c{i}") for i in range(6)]
    jobs += [lambda s, i=i: api.transfer_between_wallets(s, w, other, 300, "t", f"t{i}") for i in range(6)]
    out = _race(jobs)
    assert out.count(True) == 3 and out.count(False) == 9, out
    assert _bal(w) == 100
    _sound()


def test_opposite_transfers_do_not_deadlock(db):
    a, b, c = (_wallet(db, x, 10_000) for x in "abc")
    ring = [(a, b), (b, a), (b, c), (c, b), (c, a), (a, c)]
    jobs = [lambda s, p=p, i=i: api.transfer_between_wallets(s, *p, 10, "t", f"k{i}")
            for i, p in enumerate(ring * 4)]
    assert _race(jobs) == [True] * 24
    assert _bal(a) == _bal(b) == _bal(c) == 10_000
    _sound()


def test_one_share_paid_three_ways_at_once_is_settled_once(db, make_user):
    a, b = make_user("A"), make_user("B")
    g = groups.create_group(db, "G", a.id, [b.id])
    plan = splits.create_plan(db, g.id, a.id, "single", 700, payer_user_id=b.id)
    splits.open_period(db, plan, THIS)
    share = splits.contributions(db, g.id)[0].id
    wa, wb = _wallet(db, a.id, 1000), _wallet(db, b.id, 1000)
    pool = _wallet(db, ledger.POOL_OWNER_ID, 1000, "pool")
    c = co.create_checkout(db, plan.wallet_id, b.id, 700, "card", contribution_id=share)
    staffwork.request_pool(db, share, a.id)
    db.commit()
    out = _race([lambda s: splits.pay_from_wallet(s, share, a.id), lambda s: splits.pay_from_wallet(s, share, b.id),
                 lambda s: staffwork.decide_pool(s, share, "staff", True).status,
                 lambda s: _event(s, c, "paid", "p1", 700), lambda s: _event(s, c, "paid", "p2", 700)])
    assert out[3] == out[4] == "processed", out
    moved = [o for o in out[:3] if not isinstance(o, Exception)]
    assert len(moved) <= 1 and all(getattr(o, "status_code", 0) == 409 for o in out[:3] if isinstance(o, Exception)), out
    with session_factory()() as s:
        r = s.get(ContributionRequest, share)
        assert r.status == "paid" and r.paid_via
    # the card payment always reaches the group; at most one other payment does as well
    assert _bal(plan.wallet_id) == 700 + 700 * len(moved)
    assert _bal(wa) + _bal(wb) + _bal(pool) == 3000 - 700 * len(moved)
    _sound()


def test_opening_a_month_twice_asks_once(db, make_user):
    users = [make_user(f"U{i}") for i in range(5)]
    g = groups.create_group(db, "G", users[0].id, [u.id for u in users[1:]])
    plan_id = splits.create_plan(db, g.id, users[0].id, "equal", 1000).id
    db.commit()
    late = make_user("Late")
    out = _race([lambda s: splits.open_period(s, splits.get_plan(s, plan_id), THIS) for _ in range(5)]
                + [lambda s: groups.add_member(s, g.id, late.id).role])
    assert sorted(o for o in out[:5] if o) in ([5], [6]), out
    with session_factory()() as s:
        assert s.scalar(select(func.sum(ContributionRequest.amount_minor))) == 1000


def test_refund_and_chargeback_racing_take_back_no_more_than_came_in(db):
    w = _wallet(db, "a")
    c = co.create_checkout(db, w, "a", 1000, "card")
    db.commit()
    _event(db, c, "paid", "p", 1000)
    db.commit()
    out = _race([lambda s: _event(s, c, "refunded", "r1", 600), lambda s: _event(s, c, "refunded", "r2", 600),
                 lambda s: _event(s, c, "dispute_debit", "d1", 600, detail="dp_1:x"),
                 lambda s: _event(s, c, "dispute_debit", "d2", 600, detail="dp_1:y")])
    assert set(out) == {"processed", "held"}, out
    assert _bal(w) == 400
    _sound()


def test_cancel_racing_the_payment_never_loses_the_money(db):
    w = _wallet(db, "a")
    c = co.create_checkout(db, w, "a", 1000, "card")
    db.commit()

    def cancel(s):
        row = s.execute(select(Checkout).where(Checkout.id == c["checkout_id"]).with_for_update()).scalar_one()
        if row.status == "pending":
            row.status = "expired"

    _race([cancel, lambda s: _event(s, c, "paid", "p", 1000), cancel])
    with session_factory()() as s:
        assert s.get(Checkout, c["checkout_id"]).status == "paid"
    assert _bal(w) == 1000


def test_low_balance_is_announced_once(db):
    w = _wallet(db, "a", 1000)
    api.set_low_balance(db, w, 900)
    db.commit()
    assert _race([lambda s, i=i: api.charge_wallet(s, w, 50, "m", f"k{i}") for i in range(8)]) == [True] * 8
    _race([lambda s: service.check_wallet(s, w) for _ in range(4)])
    with session_factory()() as s:
        assert s.scalar(select(func.count()).select_from(EventLog).where(EventLog.type == "payments.wallet_low")) == 1


@pytest.mark.parametrize("seed", range(3))
def test_random_parallel_operations_balance(db, seed):
    ws = [_wallet(db, f"u{i}", 2000) for i in range(4)]

    def worker(n):
        rnd = random.Random(f"{seed}-{n}")

        def run(s):
            for i in range(25):
                a, b = rnd.sample(ws, 2)
                amt, key = rnd.randint(1, 700), f"{n % 4}-{i}"  # every key is used by two workers
                try:
                    if rnd.random() < 0.5:
                        api.transfer_between_wallets(s, a, b, amt, "m", key)
                    elif rnd.random() < 0.5:
                        api.charge_wallet(s, a, amt, "m", key)
                    else:
                        api.credit_wallet(s, a, amt, "m", key)
                    s.commit()
                except ledger.IdempotencyConflict:
                    s.rollback()
            return True

        return run

    assert _race([worker(n) for n in range(8)]) == [True] * 8
    assert all(_bal(w) >= 0 for w in ws)
    _sound()
    with session_factory()() as s:
        q = select(func.count()).select_from(LedgerTransaction).group_by(LedgerTransaction.scope, LedgerTransaction.idempotency_key)
        assert max(s.scalars(q)) == 1
