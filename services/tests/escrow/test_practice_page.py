"""The stand-in partner's payment page: a card deal can be paid on a screen in dev and test, and nowhere else."""
from __future__ import annotations

import pytest

from agora.core.config import get_settings
from agora.modules.escrow import providers
from tests.conftest import auth
from tests.escrow.test_flow_card import _accepted

D = "/v1/escrow/deals"


@pytest.fixture
def deal(client, make_user):
    buyer, seller = make_user("B"), make_user("S")
    return _accepted(client, buyer, seller), buyer, seller


def _open(client, deal_id, buyer):
    r = client.post(f"{D}/{deal_id}/fund", json={}, headers=auth(buyer))
    assert r.status_code == 200, r.text
    return r.json()["checkout_url"]


def _pay(client, deal_id, user, outcome="paid"):
    return client.post(f"{D}/{deal_id}/practice-payment", json={"outcome": outcome}, headers=auth(user))


def test_the_payment_link_is_a_page_of_the_web_app_and_paying_there_funds_the_deal(client, deal):
    deal_id, buyer, seller = deal
    assert _open(client, deal_id, buyer).endswith(f"/escrow/practice/{deal_id}")
    page = client.get(f"{D}/{deal_id}/practice-payment", headers=auth(buyer)).json()
    assert page["payable"] and page["amount_minor"] > 0 and page["your_role"] == "buyer"
    assert not client.get(f"{D}/{deal_id}/practice-payment", headers=auth(seller)).json()["payable"]
    r = _pay(client, deal_id, buyer)
    assert r.status_code == 200 and r.json()["state"] == "funded" and not r.json()["payable"]
    assert _pay(client, deal_id, buyer).json()["state"] == "funded"  # pressed twice
    audit = client.get(f"{D}/{deal_id}/audit", headers=auth(buyer)).json()
    assert [a["action"] for a in audit].count("funded") == 1


def test_a_failed_payment_leaves_the_deal_open_to_pay_again(client, deal):
    deal_id, buyer, _ = deal
    _open(client, deal_id, buyer)
    for _ in range(2):
        r = _pay(client, deal_id, buyer, "failed")
        assert r.status_code == 200 and r.json()["state"] == "accepted" and r.json()["payable"]
    assert _pay(client, deal_id, buyer).json()["state"] == "funded"


def test_a_restart_that_forgets_the_page_does_not_stop_the_payment(client, deal):
    deal_id, buyer, _ = deal
    _open(client, deal_id, buyer)
    providers.set_providers()
    assert _pay(client, deal_id, buyer).json()["state"] == "funded"


def test_only_the_buyer_pays_and_nobody_else_sees_it(client, make_user, deal):
    deal_id, buyer, seller = deal
    assert _pay(client, deal_id, buyer).status_code == 409  # the payment page was not opened yet
    _open(client, deal_id, buyer)
    assert _pay(client, deal_id, seller).status_code == 404
    eve, bot = make_user("E"), make_user("Bot", is_agent=True)
    assert _pay(client, deal_id, eve).status_code == 404
    assert client.get(f"{D}/{deal_id}/practice-payment", headers=auth(eve)).status_code == 404
    assert _pay(client, deal_id, bot).status_code == 403


@pytest.mark.parametrize("env", ["prod", "production", "staging", ""])
def test_closed_outside_dev_and_test(client, deal, monkeypatch, env):
    deal_id, buyer, _ = deal
    _open(client, deal_id, buyer)
    monkeypatch.setattr(get_settings(), "env", env)
    from agora.modules.escrow import practice

    with pytest.raises(Exception) as no:
        practice.finish(None, deal_id, buyer.id, "paid")  # refused before the database is even asked
    assert no.value.status_code == 404
    with pytest.raises(Exception) as no:
        practice.page(None, deal_id, buyer.id)
    assert no.value.status_code == 404


def test_closed_when_a_real_partner_is_in_use(client, deal, monkeypatch):
    deal_id, buyer, _ = deal
    _open(client, deal_id, buyer)

    class Real:
        name = "stripe"

    monkeypatch.setattr(providers, "_card", Real())
    assert _pay(client, deal_id, buyer).status_code == 404
    assert client.get(f"{D}/{deal_id}/practice-payment", headers=auth(buyer)).status_code == 404


def test_the_sellers_payout_account_link_leads_to_the_same_page(client, deal):
    deal_id, _, seller = deal
    here = f"http://localhost:3000/escrow/{deal_id}?tab=1"
    r = client.post(f"{D}/{deal_id}/seller-account", json={"country": "CA", "return_url": here, "refresh_url": here}, headers=auth(seller))
    assert r.json()["onboarding_url"] == f"http://localhost:3000/escrow/practice/{deal_id}"
