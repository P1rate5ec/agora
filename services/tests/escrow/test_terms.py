"""Terms: what is accepted, what a signature binds to, and what happens when they change."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.groups import create_group
from agora.core.ids import utcnow
from agora.modules.escrow import api, dealcard, service, terms
from tests.escrow import flow
from tests.escrow.flow import call, cfg, funded, hold, hook, pay, signed, states, told


@pytest.fixture(autouse=True)
def _defaults():
    cfg()


# --- creating ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [
    {"amount_minor": 0}, {"amount_minor": -5}, {"amount_minor": 10.5}, {"amount_minor": True},
    {"amount_minor": 10, "condition": "magic"}, {"amount_minor": 10, "condition": "hash_match", "params": {"sha256": "x"}},
    {"amount_minor": 10, "condition": "deadline"}, {"amount_minor": 10, "condition": "seal_unsealed"},
    {"amount_minor": 10, "condition": "score_threshold", "params": {"threshold": float("nan")}},
    {"amount_minor": 10, "condition": "score_threshold", "params": {"threshold": True}},
    {"amount_minor": 10, "deadline": "tomorrow"}, {"amount_minor": 10, "params": {"x": "y" * 9000}},
])
def test_unusable_steps_are_refused(db, make_user, bad):
    with pytest.raises(BadRequest):
        api.create_deal(db, make_user().id, make_user().id, "t", [bad])


def test_too_many_or_no_steps(db, make_user):
    a, b = make_user(), make_user()
    for ms in ([], [{"amount_minor": 1}] * 51):
        with pytest.raises(BadRequest):
            api.create_deal(db, a.id, b.id, "t", ms)


@pytest.mark.parametrize("card", [{"review_window_hours": 0.5}, {"review_window_hours": -1}, {"review_window_hours": 10**7},
                                  {"grace_hours": -1}, {"grace_hours": "soon"}, {"delivery_deadline": "soon"},
                                  {"surprise": 1}])
def test_unusable_card_terms_answer_400(client, db, make_user, card):
    a, b = make_user(), make_user()
    r = client.post(f"{flow.B}/deals", headers=flow.auth(a),
                    json={"seller_id": b.id, "title": "t", "milestones": [{"amount_minor": 5}], "card": card})
    assert r.status_code in (400, 422), r.text


def test_the_other_side_must_be_an_active_adult_human_and_the_answer_is_the_same(db, make_user):
    a = make_user()
    others = [make_user(adult_confirmed=False), make_user(status="suspended"),
              make_user(is_agent=True, owner_user_id=make_user().id)]
    said = set()
    for uid in [o.id for o in others] + ["user_nobody"]:
        with pytest.raises((BadRequest, NotFound)) as e:
            api.create_deal(db, a.id, uid, "t", [{"amount_minor": 5}])
        said.add(str(e.value.detail))
    assert len(said) == 1  # it does not tell a minor, a suspended member and an unknown id apart


def test_a_group_cannot_pay_with_bitcoin(db, make_user):
    a, b = make_user(), make_user()
    g = create_group(db, "Lab", a.id)
    with pytest.raises(BadRequest):
        api.create_deal(db, a.id, b.id, "t", [{"amount_minor": 5000}], buyer_group_id=g.id, rail="crypto", currency="BTC")


# --- signatures bind to the terms ------------------------------------------------------------------------
def test_a_signature_on_an_outdated_screen_is_refused(client, db, make_user):
    a, b = make_user(), make_user()
    d = call(client, "post", "/deals", a, seller_id=b.id, title="t", milestones=[{"amount_minor": 1000}])
    seen = call(client, "post", f"/deals/{d['id']}/propose", a)["terms_digest"]
    after = call(client, "patch", f"/deals/{d['id']}/terms", b, milestones=[{"amount_minor": 1500}])
    assert after["terms_digest"] != seen and after["total_minor"] == 1500
    call(client, "post", f"/deals/{d['id']}/sign", a, 409, terms_digest=seen)
    assert call(client, "post", f"/deals/{d['id']}/sign", a, terms_digest=after["terms_digest"])["buyer_signed"]


def test_a_change_drops_both_signatures_and_shows_the_exact_difference(client, db, make_user):
    a, b = make_user(), make_user()
    did = signed(db, a, b, (1000, 500))
    db.commit()
    out = call(client, "patch", f"/deals/{did}/terms", b, title="new title", currency="EUR",
               card={"grace_hours": 12}, milestones=[{"amount_minor": 1000, "description": "step 1"},
                                                    {"amount_minor": 700, "description": "step 2"}])
    assert out["state"] == "proposed" and not out["buyer_signed"] and not out["seller_signed"]
    diff = {c["field"]: (c["before"], c["after"]) for c in out["last_change"]["changes"]}
    assert diff == {"title": ("deal", "new title"), "currency": ("USD", "EUR"), "total_minor": (1500, 1700),
                    "card.grace_hours": (48, 12), "milestones.1.amount_minor": (500, 700)}
    assert out["last_change"]["by_role"] == "seller"
    db.expire_all()
    assert told(db, a, "escrow_terms_changed") and not told(db, b, "escrow_terms_changed")


def test_saving_the_same_terms_changes_nothing(db, make_user):
    a, b = make_user(), make_user()
    did = signed(db, a, b)
    terms.revise(db, did, a.id, {"title": "deal", "currency": "USD"})
    assert service.get_deal(db, did).state == "accepted"


def test_terms_are_fixed_after_payment_and_for_outsiders(client, db, make_user):
    a, b, x = make_user(), make_user(), make_user()
    did = funded(db, a, b)
    db.commit()
    call(client, "patch", f"/deals/{did}/terms", a, 409, title="cheaper")
    call(client, "patch", f"/deals/{did}/terms", x, 404, title="mine")
    call(client, "patch", f"/deals/{did}/terms", a, 422, seller_id=x.id)  # the parties are never editable


def test_terms_that_differ_from_the_signed_ones_cannot_be_paid(db, make_user):
    a, b = make_user(), make_user()
    did = signed(db, a, b)
    service.get_deal(db, did).seller_id = make_user().id
    db.flush()
    with pytest.raises(Conflict, match="sign the deal again"):
        service.fund(db, did, a.id)


def test_a_new_arbiter_needs_new_signatures(db, make_user):
    a, b, arb = make_user(), make_user(), make_user()
    did = signed(db, a, b)
    dealcard.nominate_arbiter(db, did, a.id, arb.id)
    deal = service.get_deal(db, did)
    assert deal.state == "proposed" and deal.buyer_signed_at is None and deal.seller_signed_at is None


def test_changed_terms_retire_the_open_payment_page_and_money_on_it_goes_back(db, make_user):
    a, b = make_user(), make_user()
    did = signed(db, a, b)
    service.fund(db, did, a.id)
    old = hold(db, did)
    terms.revise(db, did, b.id, {"milestones": [{"amount_minor": 900}]})
    assert hold(db, did) is None
    hook(db, "funded", old)
    hook(db, "funded", old)  # the partner repeats itself
    pay(db)
    assert [r["amount_minor"] for r in flow.calls("refund")] == [1000] and service.get_deal(db, did).state == "proposed"
    service.sign(db, did, a.id)
    service.sign(db, did, b.id)
    service.fund(db, did, a.id)
    assert hold(db, did) not in (None, old)
    hook(db, "funded", hold(db, did))
    assert service.get_deal(db, did).state == "funded"


# --- dates --------------------------------------------------------------------------------------------
def test_a_past_delivery_date_cannot_be_funded(db, make_user):
    a, b = make_user(), make_user()
    past = (utcnow() - timedelta(hours=1)).isoformat()
    did = signed(db, a, b, card={"delivery_deadline": past})
    with pytest.raises(Conflict, match="deadline"):
        service.fund(db, did, a.id)
    terms.revise(db, did, a.id, {"card": {"delivery_deadline": (utcnow() + timedelta(days=3)).isoformat()}})
    service.sign(db, did, a.id)
    service.sign(db, did, b.id)
    assert service.fund(db, did, a.id)["checkout_url"]


def test_both_sides_must_still_be_able_to_take_part_when_money_moves_in(db, make_user):
    a, b = make_user(), make_user()
    did = signed(db, a, b)
    b.status = "suspended"
    db.flush()
    with pytest.raises(Conflict, match="cancel"):
        service.fund(db, did, a.id)
    service.cancel(db, did, a.id)
    assert service.get_deal(db, did).state == "cancelled" and states(db, did) == ["pending"]
