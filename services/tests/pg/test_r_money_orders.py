"""One-off card payments and fee lines on real Postgres: racing workers, webhooks and clicks."""
import json
import os
import threading
import time
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import sideeffects
from agora.core.db import session_factory
from agora.core.ids import utcnow
from agora.modules.escrow import compliance, fees, payout, providers, settlement
from agora.modules.escrow.models import EscrowFee
from agora.modules.payments import inbox, integrity, ledger, orders
from agora.modules.payments.models import Checkout, LedgerTransaction
from agora.modules.payments.providers import get_provider
from agora.modules.surveys import service as surveys
from agora.modules.surveys.models import Survey

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
Q = [{"id": "q1", "type": "single", "text": "Do you use one?", "required": True, "options": ["yes", "no"]}]


@pytest.fixture(autouse=True)
def _fresh():
    compliance.set_config()
    get_provider("fake").refunds.clear()
    yield
    providers.set_providers()
    compliance.set_config()


def _race(*fns):
    barrier, out = threading.Barrier(len(fns)), [None] * len(fns)

    def run(i):
        s = session_factory()()
        try:
            barrier.wait()
            out[i] = fns[i](s)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted
            s.rollback()
            out[i] = exc
        finally:
            s.close()

    ts = [threading.Thread(target=run, args=(i,)) for i in range(len(fns))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(90)
    return out


def _work(n=6):
    """Every queued effect, as the worker runs them, until nothing is due."""
    for _ in range(n):
        with session_factory()() as s:
            sideeffects.run_pending(s, due_before=utcnow() + timedelta(days=1))
            s.commit()


def _draft(db, owner) -> str:
    sid = surveys.create(db, owner.id, {"title": "Lab notebooks", "questions": Q,
                                        "consent_text": "For a report. Totals only. Withdraw until it closes."}).id
    db.commit()
    return sid


def _publish(sid, owner_id, pay="card"):
    return lambda s: surveys.publish(s, sid, owner_id, pay)


def _paid_event(cid, eid):
    def run(s):
        c = s.get(Checkout, cid)
        fake = get_provider("fake")
        raw = json.dumps({"id": eid, "kind": "paid", "checkout_id": cid, "ref": c.provider_ref,
                          "amount_minor": c.amount_minor, "currency": c.currency}).encode()
        row = inbox.store(s, "fake", raw, {"x-fake-signature": fake.sign(raw)})
        s.commit()
        return inbox.process(s, row.id).status
    return run


def _sound(db):
    db.expire_all()
    assert integrity.check(db)["ok"]


def test_clicking_pay_together_opens_one_page(db, make_user):
    owner = make_user()
    sid = _draft(db, owner)
    out = _race(*[_publish(sid, owner.id)] * 4)
    assert len({o["checkout"]["checkout_id"] for o in out}) == 1, out


@pytest.mark.parametrize("seed", range(4))
def test_payment_wallet_publish_and_delete_race(db, make_user, seed):
    """Whatever wins: published once and paid once, and every other payment goes back to where it came from."""
    owner = make_user()
    w = ledger.get_or_create(db, "user", owner.id, "CAD").id
    ledger.credit(db, w, 500, "t", f"t:{owner.id}")
    sid = _draft(db, owner)
    cid = surveys.publish(db, sid, owner.id, "card")["checkout"]["checkout_id"]
    db.commit()
    rivals = [_paid_event(cid, f"a{seed}{cid}"), _paid_event(cid, f"b{seed}{cid}"), _publish(sid, owner.id, "wallet")]
    if seed % 2:
        rivals.append(lambda s: surveys.delete(s, sid, owner.id))
    _race(*rivals)
    _work()
    with session_factory()() as s:
        orders.settle_orders(s, utcnow() + timedelta(hours=30))
        s.commit()
    _work()
    db.expire_all()
    assert not db.scalars(select(sideeffects.SideEffect).where(sideeffects.SideEffect.status != "done")).all()
    s = db.get(Survey, sid)
    charges = len(db.scalars(select(LedgerTransaction).where(LedgerTransaction.kind == "charge")).all())
    back = sum(r["amount_minor"] for r in get_provider("fake").refunds)
    c = db.get(Checkout, cid)
    assert c.status in ("paid", "refunded")
    assert ledger.balance(db, c.wallet_id) == 0
    if s is not None:
        assert s.status == "live" and s.paid and charges == 1
        assert ledger.balance(db, w) + back == 500  # paid 500 by card and held 500: exactly one of them is spent
    else:
        assert charges <= 1 and ledger.balance(db, w) + back == 1000 - 500 * charges
    _sound(db)


def test_racing_refund_workers_ask_the_partner_once(db, make_user, monkeypatch):
    owner = make_user()
    sid = _draft(db, owner)
    cid = surveys.publish(db, sid, owner.id, "card")["checkout"]["checkout_id"]
    surveys.delete(db, sid, owner.id)
    db.commit()
    asked, real = [], get_provider("fake").refund

    def slow(**k):
        asked.append(k)
        time.sleep(0.2)
        return real(**{**k, "idempotency_key": None})

    monkeypatch.setattr(get_provider("fake"), "refund", slow)
    _race(_paid_event(cid, "p1"), _paid_event(cid, "p2"))
    worker = lambda s: sideeffects.run_pending(s, due_before=utcnow() + timedelta(days=1))
    for _ in range(3):
        _race(worker, worker, worker, lambda s: orders.settle_orders(s, utcnow() + timedelta(hours=30)))
    assert len(asked) == 1
    db.expire_all()
    assert db.get(Checkout, cid).refunded_minor == 500
    _sound(db)


def test_a_fee_is_billed_once_by_racing_workers(db, make_user):
    buyer, seller = make_user(), make_user()
    prov = providers.FakeCardEscrow()
    providers.set_providers(card=prov)
    from tests.escrow.flow import delivered, steps

    did = delivered(db, buyer, seller)
    settlement.approve_release(db, did, steps(db, did)[0].id, buyer.id)
    db.commit()
    mid = steps(db, did)[0].id
    db.commit()
    pay_it = lambda s: payout.run_payout(s, {"milestone_id": mid})
    _race(pay_it, pay_it, fees.backfill, fees.backfill)
    _work()
    db.expire_all()
    assert [(f.amount_minor, f.status) for f in db.scalars(select(EscrowFee))] == [(30, "due")]
