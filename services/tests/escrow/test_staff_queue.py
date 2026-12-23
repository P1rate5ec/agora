"""The escrow staff queue and its rules: no member text in the lists, no deciding your own deal, mediators are adults."""
import pytest
from sqlalchemy import select

from agora.modules.escrow import service, settlement
from agora.modules.escrow.models import EscrowMilestone
from agora.modules.staffaudit.models import StaffAccess
from tests.conftest import auth
from tests.escrow.test_crypto_disputes import _accepted, _no_governance

QUEUE = "/v1/escrow/staff/queue"


@pytest.fixture
def disputed(db, make_user, monkeypatch):
    monkeypatch.setattr(settlement, "_governance", _no_governance)
    buyer, seller = make_user("Buyer"), make_user("Seller")
    did = _accepted(db, buyer, seller)
    service.mark_funded(db, service.get_deal(db, did), "card")
    out = settlement.open_dispute(db, did, buyer.id, "the private statement")
    db.commit()
    return buyer, seller, did, out["dispute_id"]


def test_queue_lists_disputes_without_text_and_detail_is_logged(client, db, make_user, disputed):
    buyer, _seller, did, dispute = disputed
    mod = make_user("Mod")
    assert client.get(QUEUE, headers=auth(buyer)).status_code == 403
    r = client.get(QUEUE, headers=auth(mod, "moderator"))
    assert r.status_code == 200, r.text
    d = r.json()["disputes"][0]
    assert d["deal_id"] == did and d["local"] is True and d["you_are_part"] is False and d["undecided_minor"] > 0
    assert "private statement" not in r.text
    detail = client.get(f"/v1/escrow/staff/disputes/{dispute}", headers=auth(mod, "moderator"))
    assert detail.json()["statement"] == "the private statement"
    db.expire_all()
    seen = db.scalars(select(StaffAccess).where(StaffAccess.action == "escrow.dispute_view")).all()
    assert len(seen) == 1 and seen[0].resource_id == dispute


def test_staff_never_decide_their_own_deal(client, db, disputed):
    buyer, _seller, did, dispute = disputed
    h = auth(buyer, "moderator")
    split = {"buyer_bps": 10_000, "seller_bps": 0}
    assert client.get(QUEUE, headers=h).json()["disputes"][0]["you_are_part"] is True
    assert client.get(f"/v1/escrow/staff/disputes/{dispute}", headers=h).status_code == 403
    for path in (f"disputes/{dispute}/resolve", f"disputes/{dispute}/apply-split"):
        assert client.post(f"/v1/escrow/{path}", json=split, headers=h).status_code == 403
    assert client.post(f"/v1/escrow/disputes/{dispute}/mediator", json={"mediator_id": "x"}, headers=h).status_code == 403
    assert client.post(f"/v1/escrow/deals/{did}/funding-review", json={"accept": True}, headers=h).status_code == 403
    db.expire_all()
    assert service.get_deal(db, did).state == "disputed"


def test_mediator_must_be_an_active_adult_member_and_reason_is_kept(client, db, make_user, disputed):
    _buyer, seller, _did, dispute = disputed
    mod, ok, minor = make_user("Mod"), make_user("Med"), make_user("Young", adult_confirmed=False)
    bot = make_user("Bot", is_agent=True)
    url, h = f"/v1/escrow/disputes/{dispute}/mediator", auth(mod, "moderator")
    for bad in (minor.id, bot.id, seller.id, "nobody"):
        assert client.post(url, json={"mediator_id": bad}, headers=h).status_code == 400
    for _ in range(2):  # twice: the second changes nothing
        assert client.post(url, json={"mediator_id": ok.id, "reason": "neutral and free"}, headers=h).status_code == 200
    db.expire_all()
    rows = db.scalars(select(StaffAccess).where(StaffAccess.action == "escrow.assign_mediator")).all()
    assert rows[0].reason == "neutral and free"
    mine = client.get("/v1/escrow/disputes/mine", headers=auth(ok)).json()
    assert [c["dispute_id"] for c in mine] == [dispute] and mine[0]["statement"] == "the private statement"
    assert client.get("/v1/escrow/disputes/mine", headers=auth(seller)).json() == []
    told = [n for n in client.get("/v1/notifications", headers=auth(ok)).json()["items"] if n["kind"] == "escrow_mediator"]
    assert len(told) == 1
    r = client.post(f"/v1/escrow/disputes/{dispute}/resolve", headers=h,
                    json={"buyer_bps": 5000, "seller_bps": 5000, "reason": "half was delivered"})
    assert r.status_code == 200, r.text
    assert client.post(url, json={"mediator_id": ok.id}, headers=h).status_code == 409
    assert client.get(QUEUE, headers=h).json()["disputes"] == []


def test_stopped_payouts_are_listed_until_they_move(client, db, make_user, disputed):
    _b, _s, did, _dispute = disputed
    mod = make_user("Mod")
    ms = db.scalars(select(EscrowMilestone).where(EscrowMilestone.deal_id == did)).first()
    ms.state, ms.payout = "releasing", {"pending": True}
    db.commit()
    assert client.get(QUEUE, headers=auth(mod, "moderator")).json()["payouts"] == []
    ms.payout = {"pending": True, "escalated": True}
    db.commit()
    p = client.get(QUEUE, headers=auth(mod, "moderator")).json()["payouts"]
    assert [x["milestone_id"] for x in p] == [ms.id] and p[0]["escalated"] is True
