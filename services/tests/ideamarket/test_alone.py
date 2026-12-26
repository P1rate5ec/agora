"""The idea market with every other switchable module off: ideas are shared, matched and signed; paid terms are refused in
plain words instead of being signed and then impossible to pay."""
import pytest

from tests.alone import only
from tests.conftest import auth
from tests.ideamarket import test_flow as flow


@pytest.fixture(autouse=True)
def _flag(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_IDEAMARKET", "1")


def test_an_idea_is_matched_and_signed_alone(client, make_user):
    owner, builder = make_user("O"), make_user("B")
    share = {"revenue_share_pct": 5, "years": 5}
    with only("ideamarket"):
        refused = client.post(f"{flow.P}/ideas", json={**flow.BODY, "publish": True, "acknowledge_disclosure": True}, headers=auth(owner))
        assert refused.status_code == 400 and "not available here yet" in refused.json()["detail"]
        iid = flow.post(client, owner, terms=share)["id"]
        mid = flow.ok(flow.interest(client, iid, builder))["id"]
        flow.ok(flow.act(client, mid, "accept", owner))
        flow.ok(flow.sign(client, mid, owner))
        m = flow.ok(flow.sign(client, mid, builder))
        assert m["status"] == "signed" and m["can_read_full_text"] and m["payments_available"] is False
        assert flow.ok(client.get(f"{flow.P}/ideas/{iid}", headers=auth(builder)))["full_text"] == flow.SECRET


def test_an_idea_priced_before_deals_were_switched_off_still_goes_through(client, make_user):
    owner, builder = make_user("O"), make_user("B")
    iid = flow.post(client, owner)["id"]
    with only("ideamarket"):
        mid = flow.ok(flow.interest(client, iid, builder))["id"]
        flow.ok(flow.act(client, mid, "accept", owner))
        flow.ok(flow.sign(client, mid, owner))
        assert flow.ok(flow.sign(client, mid, builder))["status"] == "signed"
        assert flow.ok(flow.act(client, mid, "deal", builder))["deal_id"] is None
