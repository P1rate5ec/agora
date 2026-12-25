"""Two people act on one deal at the same moment, on real Postgres: one order of events wins, and money moves once."""
# ruff: noqa: B023 - every race is joined before the loop goes on
from __future__ import annotations

import json
import os
import threading
from datetime import timedelta

import pytest
from fastapi import HTTPException

from agora.core import sideeffects
from agora.core.db import session_factory
from agora.core.ids import utcnow
from agora.modules.escrow import (
    agreement,
    api,
    arbiterdraw,
    compliance,
    dealcard,
    disputes,
    providers,
    rules,
    service,
    settlement,
)

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
ROUNDS = 6


@pytest.fixture(autouse=True)
def _world(monkeypatch):
    providers.set_providers()
    compliance.set_config()

    def off():
        raise ImportError("off")

    monkeypatch.setattr(settlement, "_governance", off)
    yield
    providers.set_providers()


def race(*fns):
    """Each function in its own session and thread, started together. Returns results (or the exception)."""
    barrier, out = threading.Barrier(len(fns)), [None] * len(fns)

    def run(i):
        s = session_factory()()
        try:
            barrier.wait()
            out[i] = fns[i](s)
            s.commit()
            out[i] = "ok" if out[i] is None or not isinstance(out[i], str) else out[i]
        except Exception as exc:  # noqa: BLE001 - collected and asserted
            s.rollback()
            out[i] = exc
        finally:
            s.close()

    ts = [threading.Thread(target=run, args=(i,)) for i in range(len(fns))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    for o in out:  # losing is fine; a crash or a deadlock is not
        assert o == "ok" or isinstance(o, HTTPException), repr(o)
    return [o == "ok" for o in out]


def deal(db, make_user, upto="accepted", amounts=(1000,), arbiter=False, card=None):
    a, b, arb = make_user(), make_user(), make_user()
    did = api.create_deal(db, a.id, b.id, "deal", [{"amount_minor": x} for x in amounts], card=card)["id"]
    if arbiter:
        dealcard.nominate_arbiter(db, did, a.id, arb.id)
    service.propose(db, did, a.id)
    if arbiter:
        dealcard.respond_arbiter(db, did, arb.id, True)
    order = ["proposed", "accepted", "paying", "funded", "delivered", "disputed"]
    level = order.index(upto)
    if level >= 1:
        service.sign(db, did, a.id)
        service.sign(db, did, b.id)
    if level >= 2:
        service.fund(db, did, a.id)
    if level >= 3:
        hook(db, "funded", service.get_deal(db, did).hold_ref)
    if level >= 4:
        for m in service.milestones(db, did):
            service.deliver(db, did, m.id, b.id)
    if level >= 5:
        settlement.open_dispute(db, did, a.id, "no")
    db.commit()
    return did, a.id, b.id, arb.id


def hook(db, kind, ref, **data):
    body = json.dumps({"type": kind, "hold_ref": ref, **data}).encode()
    service.card_webhook(db, body, providers.get_card_provider().sign(body))


def after(db, did):
    """Run what waits, then return the deal, its step states and the money that moved."""
    db.expire_all()
    sideeffects.drain(db)
    db.commit()
    db.expire_all()
    moved = [(op, c["amount_minor"]) for op, c in providers.get_card_provider().calls if op in ("release", "refund")]
    providers.get_card_provider().calls.clear()
    return service.get_deal(db, did), [m.state for m in service.milestones(db, did)], moved


def test_both_sides_sign_together(db, make_user):
    for _ in range(ROUNDS):
        did, a, b, _ = deal(db, make_user, "proposed")
        assert race(lambda s: service.sign(s, did, a), lambda s: service.sign(s, did, b)) == [True, True]
        assert after(db, did)[0].state == "accepted"


def test_signing_while_the_terms_change(db, make_user):
    from agora.modules.escrow import terms

    for _ in range(ROUNDS):
        did, a, b, _ = deal(db, make_user, "proposed")
        service.sign(db, did, a)
        db.commit()
        race(lambda s: service.sign(s, did, b), lambda s: terms.revise(s, did, a, {"milestones": [{"amount_minor": 1}]}))
        d = after(db, did)[0]
        assert d.total_minor == 1 and d.state == "proposed" and d.buyer_signed_at is None  # never signed for the old price


def test_cancelling_while_the_payment_arrives(db, make_user):
    for _ in range(ROUNDS):
        did, _a, b, _ = deal(db, make_user, "paying")
        ref = service.get_deal(db, did).hold_ref
        race(lambda s: service.cancel(s, did, b), lambda s: hook(s, "funded", ref))
        d, _st, moved = after(db, did)
        assert (d.state, moved) in (("funded", []), ("cancelled", [("refund", 1000)]))


def test_delivering_while_the_time_limit_refunds(db, make_user):
    for _ in range(ROUNDS):
        due = (utcnow() + timedelta(hours=1)).isoformat()
        did, _a, b, _ = deal(db, make_user, "funded", card={"delivery_deadline": due, "grace_hours": 0})
        mid = service.milestones(db, did)[0].id
        db.commit()
        race(lambda s: service.deliver(s, did, mid, b), lambda s: rules.tick(s, utcnow() + timedelta(hours=2)))
        d, st, moved = after(db, did)
        assert (st, moved) in ((["delivered"], []), (["refunded"], [("refund", 1000)])), (d.state, st, moved)


def test_approving_while_the_other_side_disputes(db, make_user):
    for _ in range(ROUNDS):
        did, a, b, _ = deal(db, make_user, "delivered", (600, 400))
        first = service.milestones(db, did)[0].id
        db.commit()
        race(lambda s: settlement.approve_release(s, did, first, a), lambda s: settlement.open_dispute(s, did, b, "no"))
        d, st, moved = after(db, did)
        assert d.state == "disputed" and (st[0], moved) in (("released", [("release", 600)]), ("delivered", []))


def test_asking_for_changes_while_the_time_limit_pays(db, make_user):
    for _ in range(ROUNDS):
        did, a, _b, _ = deal(db, make_user, "delivered")
        mid = service.milestones(db, did)[0].id
        db.commit()
        race(lambda s: service.request_changes(s, did, mid, a, "x"), lambda s: rules.tick(s, utcnow() + timedelta(days=4)))
        _d, st, moved = after(db, did)
        assert (st, moved) in ((["pending"], []), (["released"], [("release", 1000)]))


def test_two_decisions_on_one_dispute(db, make_user):
    for _ in range(ROUNDS):
        did, a, _b, arb = deal(db, make_user, "disputed", arbiter=True)
        d = service.get_deal(db, did)
        disputes.opened_event(db, d).created_at = utcnow() - timedelta(days=8)
        agreement.propose_settlement(db, did, _b, 5000)
        offer, case = agreement.offer_of(d)["id"], d.dispute_id
        db.commit()
        won = race(lambda s: dealcard.decide(s, did, arb, "refund_buyer"),
                   lambda s: agreement.accept_settlement(s, did, a, offer),
                   lambda s: settlement.resolve_local(s, case, "staff", True, 0, 10000))
        d, _st, moved = after(db, did)
        assert sum(won) == 1 and d.state == "closed" and sum(m[1] for m in moved) == 1000


def test_taking_a_dispute_back_while_it_is_decided(db, make_user):
    for _ in range(ROUNDS):
        did, a, _b, arb = deal(db, make_user, "disputed", arbiter=True)
        won = race(lambda s: disputes.withdraw_dispute(s, did, a), lambda s: dealcard.decide(s, did, arb, "pay_seller"))
        d, _st, moved = after(db, did)
        assert sum(won) == 1 and (d.state, moved) in (("in_progress", []), ("closed", [("release", 1000)]))


def test_accepting_an_offer_while_a_step_is_approved(db, make_user):
    for _ in range(ROUNDS):
        did, a, b, _ = deal(db, make_user, "delivered", (600, 400))
        agreement.propose_settlement(db, did, a, 10000)
        offer, first = agreement.offer_of(service.get_deal(db, did))["id"], service.milestones(db, did)[0].id
        db.commit()
        race(lambda s: agreement.accept_settlement(s, did, b, offer), lambda s: settlement.approve_release(s, did, first, a))
        _d, st, moved = after(db, did)
        assert (st, sorted(moved)) in ((["refunded", "refunded"], [("refund", 400), ("refund", 600)]),
                                       (["released", "delivered"], [("release", 600)]))


def test_both_sides_strike_together(db, make_user, monkeypatch):
    from agora.modules.matching import api as matching

    pool = [make_user() for _ in range(6)]
    monkeypatch.setattr(matching, "search_people", lambda db, text, exclude_user_ids=(), limit=20: [
        {"user_id": i} for i in ids if i not in exclude_user_ids])
    ids = [u.id for u in pool]
    for _ in range(ROUNDS):
        did, a, b, _ = deal(db, make_user, "accepted")
        c = arbiterdraw.propose_candidates(db, did, a)
        db.commit()
        won = race(lambda s: arbiterdraw.strike(s, did, a, c[0]), lambda s: arbiterdraw.strike(s, did, b, c[0]))
        assert sum(won) == 1  # not the same person twice
        late = b if won[0] else a
        arbiterdraw.strike(db, did, late, c[1])
        db.commit()
        assert after(db, did)[0].arbiter_id == c[2]


def test_two_payments_of_one_failed_payout(db, make_user):
    from agora.modules.escrow import payout

    did, a, b, _ = deal(db, make_user, "delivered")
    mid = service.milestones(db, did)[0].id
    settlement.approve_release(db, did, mid, a)
    db.commit()
    sideeffects.drain(db)
    db.commit()
    ref = next(c for op, c in providers.get_card_provider().calls if op == "release")["ref"]
    hook(db, "release_failed", None, object_id=ref, status="failed", event_id="e")
    db.commit()
    providers.get_card_provider().calls.clear()
    race(*[lambda s, who=who: payout.retry(s, did, mid, who) for who in (a, b, a)])
    _d, st, moved = after(db, did)
    assert st == ["released"] and moved == [("release", 1000)]


def test_two_time_out_jobs(db, make_user):
    dids = [deal(db, make_user, "delivered")[0] for _ in range(4)]
    late = utcnow() + timedelta(days=4)
    race(*[lambda s: rules.tick(s, late)] * 3)
    moved = after(db, dids[0])[2]
    assert moved == [("release", 1000)] * 4 and all(service.get_deal(db, d).state == "closed" for d in dids)


def test_two_signatures_at_once_broadcast_once(db, make_user):
    pytest.importorskip("embit")
    from agora.modules.escrow import spends
    from tests.escrow import btc

    with btc.node() as n:
        did, _addr, who = btc.paid(db, make_user, n)
        mid = service.milestones(db, did)[0].id
        service.deliver(db, did, mid, who["seller"].id)
        settlement.approve_release(db, did, mid, who["buyer"].id)
        d = service.get_deal(db, did)
        psbt = spends.describe(d, spends.get(db, d, service.milestones(db, did)[0].payout["psbt_id"]), True)["psbt"]
        ids = {r: who[r].id for r in ("buyer", "seller")}
        db.commit()
        assert race(*[lambda s, r=r: settlement.cosign(s, did, mid, ids[r], btc.with_key(psbt, r)) for r in ids]) == [True, True]
        db.expire_all()
        assert service.milestones(db, did)[0].state == "released" and len(n.sent) == 1
