"""A completed deal moves ownership of registered work only when the signed terms say so and name the share."""
import pytest

from agora.core import groups
from agora.core.errors import BadRequest, Conflict
from agora.modules.escrow import api, service, settlement, terms
from agora.modules.ipregistry import api as registry

from .flow import cfg, delivered, funded, pay, signed, steps


@pytest.fixture(autouse=True)
def _titles_on(monkeypatch):
    cfg()
    monkeypatch.setenv("AGORA_FLAG_IP_TITLES", "1")


def _title(db, *owners, sha="a" * 64):
    t = registry.create_title(db, owners[0][0].id, "dataset", "Soil cores", sha,
                              owners=[{"user_id": u.id, "name": "", "share_bps": bps} for u, bps in owners])
    for u, _ in owners[1:]:
        registry.cosign_title(db, t["id"], u.id)
    return t["id"]


def _shares(db, tid):
    return {o["user_id"]: o["share_bps"] for o in registry.get_title(db, tid)["owners"]}


def _card(tid, share=None):
    return {"licence": {"terms": "research use", "ipregistry_record_ids": [tid],
                        **({"transfer_share_bps": share} if share is not None else {})}}


def _complete(db, buyer, seller, card):
    did = delivered(db, buyer, seller, card=card)
    settlement.approve_release(db, did, steps(db, did)[0].id, buyer.id)
    pay(db)
    assert service.get_deal(db, did).state == "closed"
    return did


def _actions(db, did):
    from agora.modules.escrow import views

    return [e["action"] for e in views.audit(db, service.get_deal(db, did), "x")]


def test_a_licence_deal_leaves_ownership_alone(db, make_user):
    buyer, seller = make_user(), make_user()
    tid = _title(db, (seller, 10_000))
    did = _complete(db, buyer, seller, _card(tid))
    assert _shares(db, tid) == {seller.id: 10_000} and "title_transferred" not in _actions(db, did)


def test_a_signed_transfer_moves_the_whole_share(db, make_user):
    buyer, seller, other = make_user(), make_user(), make_user()
    tid = _title(db, (seller, 6_000), (other, 4_000))
    did = _complete(db, buyer, seller, _card(tid, 6_000))
    assert _shares(db, tid) == {buyer.id: 6_000, other.id: 4_000} and "title_transferred" in _actions(db, did)


def test_a_part_of_a_share_is_never_rounded_up_to_all_of_it(db, make_user):
    """With a registry that can move a part, exactly that part moves; with one that cannot, both people are told."""
    buyer, seller = make_user(), make_user()
    tid = _title(db, (seller, 10_000))
    did = _complete(db, buyer, seller, _card(tid, 2_500))
    done = "title_transferred" in _actions(db, did)
    assert _shares(db, tid) == ({seller.id: 7_500, buyer.id: 2_500} if done else {seller.id: 10_000})
    assert done or "title_transfer_waiting" in _actions(db, did)


def test_the_seller_cannot_promise_what_they_do_not_own(db, make_user):
    buyer, seller, other = make_user(), make_user(), make_user()
    tid = _title(db, (seller, 6_000), (other, 4_000))
    did = api.create_deal(db, buyer.id, seller.id, "deal", [{"amount_minor": 1000}], card=_card(tid, 7_000))["id"]
    service.propose(db, did, buyer.id)
    with pytest.raises(Conflict):
        service.sign(db, did, seller.id)


@pytest.mark.parametrize("bad", [-1, 10_001, "all", 1.5, True])
def test_a_share_must_be_a_share(db, make_user, bad):
    buyer, seller = make_user(), make_user()
    with pytest.raises(BadRequest):
        api.create_deal(db, buyer.id, seller.id, "deal", [{"amount_minor": 1000}], card=_card("t1", bad))


def test_a_transfer_needs_a_named_work_and_a_person_as_buyer(db, make_user, monkeypatch):
    buyer, seller = make_user(), make_user()
    g = groups.create_group(db, "Lab", buyer.id, [])
    one = [{"amount_minor": 1000}]
    with pytest.raises(BadRequest):
        api.create_deal(db, buyer.id, seller.id, "d", one, card={"licence": {"terms": "", "transfer_share_bps": 100}})
    with pytest.raises(BadRequest):
        api.create_deal(db, buyer.id, seller.id, "d", one, buyer_group_id=g.id, card=_card("t1", 100))
    monkeypatch.setenv("AGORA_FLAG_IP_TITLES", "0")
    with pytest.raises(BadRequest):
        api.create_deal(db, buyer.id, seller.id, "d", one, card=_card("t1", 100))


def test_adding_a_transfer_later_makes_both_sign_again(db, make_user):
    buyer, seller = make_user(), make_user()
    tid = _title(db, (seller, 10_000))
    did = signed(db, buyer, seller, card=_card(tid))
    terms.revise(db, did, buyer.id, {"card": _card(tid, 10_000)})
    deal = service.get_deal(db, did)
    assert deal.state == "proposed" and deal.seller_signed_at is None
    assert terms.last_change(db, deal)["changes"][0]["field"] == "card.licence"


def test_a_refund_moves_nothing(db, make_user):
    buyer, seller = make_user(), make_user()
    tid = _title(db, (seller, 10_000))
    did = funded(db, buyer, seller, card=_card(tid, 10_000))
    api.refund_milestone(db, did, steps(db, did)[0].id)
    pay(db)
    assert _shares(db, tid) == {seller.id: 10_000}


def test_a_dispute_decided_wholly_for_the_seller_moves_the_agreed_share(db, make_user, monkeypatch):
    monkeypatch.setattr(settlement, "_governance", lambda: (_ for _ in ()).throw(ImportError()))
    buyer, seller, mod = make_user(), make_user(), make_user()
    tid = _title(db, (seller, 10_000))
    did = delivered(db, buyer, seller, card=_card(tid, 10_000))
    case = settlement.open_dispute(db, did, buyer.id, "no")["dispute_id"]
    settlement.resolve_local(db, case, mod.id, True, 0, 10_000)
    pay(db)
    assert _shares(db, tid) == {buyer.id: 10_000}
