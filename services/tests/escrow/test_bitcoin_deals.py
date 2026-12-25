"""Whole Bitcoin deals on the real PSBT coordinator: stored payments, restarts, decisions over several steps, leftovers."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("embit")

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.modules.escrow import agreement, dealcard, rules, service, settlement, spends
from agora.modules.escrow.models import EscrowSpend
from tests.escrow import btc, flow
from tests.escrow.btc import node, paid, ready, restart, with_key
from tests.escrow.flow import call, states


def _sign(db, did, who, role, spend_id=None):
    deal = service.get_deal(db, did)
    row = spends.get(db, deal, spend_id) if spend_id else spends.of_deal(db, deal, "pending")[-1]
    psbt = spends.describe(deal, spends.get(db, deal, row.id), with_psbt=True)["psbt"]
    settlement.sign_spend(db, deal, spends.get(db, deal, row.id), who[role].id, with_key(psbt, role))
    return row.id


def _deliver(db, did, who):
    for m in flow.steps(db, did):
        service.deliver(db, did, m.id, who["seller"].id, note="done")


def test_signatures_survive_a_restart(db, make_user):
    with node() as n:
        did, _addr, who = paid(db, make_user, n)
        _deliver(db, did, who)
        ms = flow.steps(db, did)[0]
        settlement.approve_release(db, did, ms.id, who["buyer"].id)
        _sign(db, did, who, "buyer")
        db.commit()
        restart(n)
        db.expire_all()
        assert states(db, did) == ["releasing"]
        _sign(db, did, who, "seller")
        assert states(db, did) == ["released"] and service.get_deal(db, did).state == "closed"
        fee = db.query(EscrowSpend).one().data["miner_fee"]
        assert (n.paid_to("seller"), n.paid_to("fee")) == (97_000 - fee, 3_000) and len(n.sent) == 1


def test_only_public_data_is_stored(db, make_user):
    with node() as n:
        did, _addr, who = paid(db, make_user, n)
        _deliver(db, did, who)
        settlement.approve_release(db, did, flow.steps(db, did)[0].id, who["buyer"].id)
        _sign(db, did, who, "buyer")
        text = json.dumps(db.query(EscrowSpend).one().data)
        for role in btc.KEY:
            assert btc.KEY[role].wif() not in text and btc.KEY[role].serialize().hex() not in text


def test_a_ruling_over_several_steps_is_one_transaction(db, make_user):
    with node() as n:
        did, _addr, who = paid(db, make_user, n, (60_000, 40_000, 100_000))
        _deliver(db, did, who)
        settlement.open_dispute(db, did, who["buyer"].id, "no")
        dealcard.decide(db, did, who["arbiter"].id, "split", 5000)
        assert len(spends.of_deal(db, service.get_deal(db, did), "pending")) == 1
        with pytest.raises(Forbidden):  # an equal split is signed by the arbiter and the buyer
            _sign(db, did, who, "seller")
        restart(n)
        _sign(db, did, who, "arbiter")
        _sign(db, did, who, "buyer")
        assert states(db, did) == ["split"] * 3 and len(n.sent) == 1 and service.get_deal(db, did).state == "closed"
        fee = db.query(EscrowSpend).one().data["miner_fee"]
        assert n.paid_to("buyer") + n.paid_to("seller") + n.paid_to("fee") == 200_000 - fee


def test_a_ruling_replaces_an_unsigned_release(db, make_user):
    with node() as n:
        did, _addr, who = paid(db, make_user, n)
        _deliver(db, did, who)
        settlement.approve_release(db, did, flow.steps(db, did)[0].id, who["buyer"].id)
        old = _sign(db, did, who, "buyer")
        spends.describe(service.get_deal(db, did), spends.get(db, service.get_deal(db, did), old), with_psbt=True)
        settlement.open_dispute(db, did, who["seller"].id, "they take too long")
        dealcard.decide(db, did, who["arbiter"].id, "refund_buyer")
        with pytest.raises(Conflict, match="replaced"):
            _sign(db, did, who, "seller", old)
        _sign(db, did, who, "arbiter")
        _sign(db, did, who, "buyer")
        assert states(db, did) == ["refunded"] and n.paid_to("seller") == 0 and n.paid_to("buyer") > 99_000


def test_steps_paid_one_after_another_use_the_change(db, make_user):
    with node() as n:
        did, _addr, who = paid(db, make_user, n, (60_000, 40_000))
        _deliver(db, did, who)
        first, second = flow.steps(db, did)
        settlement.approve_release(db, did, first.id, who["buyer"].id)
        _sign(db, did, who, "buyer")
        with pytest.raises(Conflict), db.begin_nested():  # the only coin is in the first payment
            settlement.approve_release(db, did, second.id, who["buyer"].id)
        _sign(db, did, who, "seller")
        n.mine()
        settlement.approve_release(db, did, second.id, who["buyer"].id)
        _sign(db, did, who, "seller")
        _sign(db, did, who, "buyer")
        assert states(db, did) == ["released", "released"] and len(n.sent) == 2


def test_an_agreement_needs_no_arbiter(db, make_user):
    with node() as n:
        did, _addr, who = paid(db, make_user, n, (60_000, 40_000))
        agreement.propose_settlement(db, did, who["seller"].id, 10_000)
        agreement.accept_settlement(db, did, who["buyer"].id, agreement.offer_of(service.get_deal(db, did))["id"])
        with pytest.raises(Forbidden):
            _sign(db, did, who, "arbiter")
        _sign(db, did, who, "buyer")
        _sign(db, did, who, "seller")
        assert states(db, did) == ["refunded", "refunded"] and n.paid_to("seller") == 0


def test_the_deposit_needs_the_configured_confirmations(db, make_user):
    with node(min_conf=3) as n:
        did, address, who = ready(db, make_user)
        n.pay(address, 100_000, conf=1)
        deal = service.check_chain_funding(db, did, who["buyer"].id)
        assert deal.state == "accepted" and deal.meta["deposit"]["seen_minor"] == 100_000
        assert deal.meta["deposit"]["confirmed_minor"] == 0
        with pytest.raises(Conflict):  # the money is on its way: no cancelling over it
            service.cancel(db, did, who["seller"].id)
        n.mine(2)
        assert service.check_chain_funding(db, did, who["buyer"].id).state == "funded"


def test_keys_terms_and_arbiter_are_fixed_once_the_address_is_out(db, make_user):
    from agora.modules.escrow import terms

    with node():
        did, address, who = ready(db, make_user)
        other = btc.ec.PrivateKey(flow.seed("other")).get_public_key().sec().hex()
        for act in (lambda: service.set_pubkey(db, did, who["seller"].id, other),
                    lambda: terms.revise(db, did, who["buyer"].id, {"title": "x"}),
                    lambda: dealcard.nominate_arbiter(db, did, who["buyer"].id, make_user().id)):
            with pytest.raises(Conflict):
                act()
        assert service.get_deal(db, did).address == address
        service.set_payout_address(db, did, who["seller"].id, btc.addr("new wallet"))  # this may still change


def test_coins_after_a_cancellation_and_overpayment_go_back_to_the_buyer(db, make_user):
    with node() as n:
        did, address, who = ready(db, make_user)
        service.cancel(db, did, who["seller"].id)
        n.pay(address, 100_000)
        deal = service.check_chain_funding(db, did, who["buyer"].id)
        assert deal.state == "cancelled" and deal.meta["deposit"]["confirmed_minor"] == 100_000
        spends.recover(db, deal, who["buyer"].id)
        assert spends.recover(db, deal, who["buyer"].id).id == _sign(db, did, who, "buyer")  # asked twice: one payment
        _sign(db, did, who, "arbiter")  # the seller is not needed
        assert n.paid_to("buyer") > 99_000 and deal.state == "cancelled"
        with pytest.raises(Conflict, match="no confirmed coins"):
            spends.recover(db, deal, who["buyer"].id)


def test_a_refused_payment_can_be_prepared_again(client, db, make_user):
    with node() as n:
        did, _addr, who = paid(db, make_user, n)
        _deliver(db, did, who)
        db.commit()
        mid, base = flow.steps(db, did)[0].id, f"/deals/{did}"
        call(client, "post", f"{base}/milestones/{mid}/approve", who["buyer"])
        pid = call(client, "get", base, who["buyer"])["spends"][0]["psbt_id"]
        turn = {r: call(client, "get", "/deals", who[r])[0]["your_turn"] for r in ("buyer", "seller", "arbiter")}
        assert turn == {"buyer": True, "seller": True, "arbiter": False}  # both still have to sign
        stranger = make_user()
        call(client, "get", f"{base}/spends/{pid}", stranger, 404)
        for role in ("buyer", "seller"):
            psbt = call(client, "get", f"{base}/spends/{pid}", who[role])["psbt"]
            n.refuse = role == "seller"
            call(client, "post", f"{base}/spends/{pid}/sign", who[role], 409 if n.refuse else 200, psbt=with_key(psbt, role))
        n.refuse = False
        fresh = call(client, "post", f"{base}/spends/{pid}/rebuild", who["seller"])["spends"]
        assert [s["signed"] for s in fresh] == [[]] and fresh[0]["psbt_id"] != pid
        for role in ("seller", "buyer"):
            psbt = call(client, "get", f"{base}/spends/{fresh[0]['psbt_id']}", who[role])["psbt"]
            out = call(client, "post", f"{base}/spends/{fresh[0]['psbt_id']}/sign", who[role], psbt=with_key(psbt, role))
        assert out["state"] == "closed" and len(n.sent) == 1


def test_a_signature_for_other_outputs_is_refused(db, make_user):
    with node() as n:
        did, _addr, who = paid(db, make_user, n)
        _deliver(db, did, who)
        settlement.approve_release(db, did, flow.steps(db, did)[0].id, who["buyer"].id)
        deal = service.get_deal(db, did)
        row = spends.of_deal(db, deal, "pending")[0]
        p = btc.PSBT.from_string(spends.describe(deal, spends.get(db, deal, row.id), True)["psbt"])
        p.outputs[0].value -= 1_000
        p.sign_with(btc.KEY["seller"])
        with pytest.raises(BadRequest):
            settlement.sign_spend(db, deal, row, who["seller"].id, p.to_string())


def test_broadcast_payments_are_followed_until_confirmed(db, make_user):
    with node() as n:
        did, _addr, who = paid(db, make_user, n)
        _deliver(db, did, who)
        settlement.approve_release(db, did, flow.steps(db, did)[0].id, who["buyer"].id)
        _sign(db, did, who, "buyer")
        _sign(db, did, who, "seller")
        row = db.query(EscrowSpend).one()
        assert row.status == "broadcast"
        del n.depth[row.txid]  # the node forgot it
        rules.tick(db)
        assert row.status == "broadcast" and row.txid in n.depth
        n.mine()
        rules.tick(db)
        assert row.status == "confirmed"


def test_no_deposit_address_without_payout_addresses(db, make_user):
    with node():
        a, b, arb = make_user(), make_user(), make_user()
        did = flow.signed(db, a, b, (100_000,), rail="crypto", currency="BTC")
        service.set_pubkey(db, did, a.id, btc.PUB["buyer"], btc.addr("buyer"))
        service.set_pubkey(db, did, b.id, btc.PUB["seller"])
        dealcard.nominate_arbiter(db, did, a.id, arb.id)
        dealcard.respond_arbiter(db, did, arb.id, True, btc.PUB["arbiter"])
        service.sign(db, did, a.id)
        service.sign(db, did, b.id)
        with pytest.raises(Conflict, match="payout address"):
            service.fund(db, did, a.id)
        with pytest.raises(NotFound):
            service.set_payout_address(db, did, arb.id, btc.addr("arbiter"))
        service.set_payout_address(db, did, b.id, btc.addr("seller"))
        assert service.fund(db, did, a.id)["address"]


def test_two_keys_or_addresses_that_are_the_same_are_refused(db, make_user):
    with node():
        a, b = make_user(), make_user()
        did = flow.signed(db, a, b, (100_000,), rail="crypto", currency="BTC")
        service.set_pubkey(db, did, a.id, btc.PUB["buyer"], btc.addr("buyer"))
        for key, address in ((btc.PUB["buyer"], None), (btc.PUB["seller"], btc.addr("buyer")), ("02" + "ff" * 32, None),
                             ("02" + "00" * 31 + "05", None), (btc.PUB["seller"], btc.addr("x")[:-1] + "q")):
            with pytest.raises(BadRequest):
                service.set_pubkey(db, did, b.id, key, address)
