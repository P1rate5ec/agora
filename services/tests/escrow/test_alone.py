"""Deals with every other switchable module off: no registry, no seals, no rooms, no wallets, no agent passports."""
from agora.core import sideeffects
from agora.modules.escrow import dealcard, rules
from tests.alone import only
from tests.conftest import auth
from tests.escrow import test_flow_card as flow


def test_a_card_deal_runs_from_draft_to_paid_alone(client, db, make_user):
    with only("escrow"):
        flow.test_happy_path_card(client, make_user, db)
        sideeffects.drain(db)
        rules.tick(db)


def test_a_disputed_deal_and_its_card_work_alone(client, db, make_user):
    buyer, seller = make_user("B"), make_user("S")
    with only("escrow"):
        deal_id = flow._funded(client, buyer, seller)
        assert client.get(f"/v1/escrow/deals/{deal_id}/card", headers=auth(buyer)).status_code == 200
        r = client.post(f"/v1/escrow/deals/{deal_id}/dispute", json={"statement": "nothing arrived"}, headers=auth(buyer))
        assert r.status_code == 200, r.text
        assert client.get(f"/v1/escrow/deals/{deal_id}", headers=auth(seller)).json()["state"] == "disputed"
        assert client.get(f"/v1/escrow/deals/{deal_id}/evidence-pack", headers=auth(buyer)).status_code == 200
        assert dealcard.build_card(db, deal_id, buyer.id)
        rules.tick(db)
