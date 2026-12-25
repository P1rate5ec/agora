"""The maker never learns who in a lab acted; pages are full; who pays whom."""
from __future__ import annotations

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.moderation import service as moderation
from agora.modules.notifications.models import NotificationItem
from agora.modules.pilotmatch import matching
from agora.modules.pilotmatch.models import PMInvite, PMPilot
from tests.conftest import auth

BASE = "/v1/pilotmatch"


@pytest.fixture
def lab(client, db, make_user, monkeypatch):
    """(maker, lab admin, lab member, group, accept(offers) -> (pilot id, invite id, answer))"""
    monkeypatch.setattr(matching, "_people_boost", lambda *_: {})
    maker, admin, member = make_user("Maker"), make_user("Lab Admin"), make_user("Lab Member")
    g = groups.create_group(db, "Cryo", admin.id, [member.id], description="cryo-EM structural biology")
    db.commit()
    client.put(f"{BASE}/groups/{g.id}/optin", json={}, headers=auth(admin))

    def accept(**offers):
        body = {"title": "Picker", "tool_description": "cryo particles", "field": "structural biology", "offers": offers}
        r = client.post(f"{BASE}/pilots", json=body, headers=auth(maker))
        assert r.status_code == 201, r.text
        client.post(f"{BASE}/pilots/{r.json()['id']}/open", headers=auth(maker))
        iid = client.get(f"{BASE}/inbox", headers=auth(admin)).json()[0]["invite_id"]
        a = client.post(f"{BASE}/invites/{iid}/accept", json={"accept_terms": True}, headers=auth(admin))
        assert a.status_code == 200, a.text
        return r.json()["id"], iid, a.json()

    return maker, admin, member, g, accept


def test_no_notice_names_the_lab_member(client, db, lab):
    maker, admin, member, _g, accept = lab
    _pid, iid, _ = accept()
    moderation.block(db, maker.id, member.id)  # and a missing alert after blocking a suspect would name them too
    db.commit()
    check = client.post(f"{BASE}/invites/{iid}/checkins", json={"status": "on_track"}, headers=auth(member))
    assert check.status_code == 201
    assert client.post(f"{BASE}/invites/{iid}/feedback", json={"outcome": "worked"}, headers=auth(admin)).status_code == 200
    db.expire_all()
    items = [i for i in db.query(NotificationItem).filter_by(user_id=maker.id) if i.kind.startswith("pilotmatch.")]
    assert sorted(i.kind for i in items) == ["pilotmatch.accepted", "pilotmatch.checkin", "pilotmatch.feedback"]
    text = client.get("/v1/notifications", headers=auth(maker)).text + str([i.data for i in items])
    assert admin.id not in text and member.id not in text


def test_the_maker_pays_and_the_lab_admin_is_paid(client, db, lab, monkeypatch):
    from agora.modules.escrow import api as escrow

    monkeypatch.setenv("AGORA_FEATURE_ESCROW", "ga")
    maker, admin, _m, _g, accept = lab
    _pid, iid, out = accept(payment_minor=50_000)
    deal = escrow.deal_status(db, out["escrow_deal_id"])  # made by the real escrow module
    assert (deal["buyer_id"], deal["seller_id"], deal["total_minor"], deal["state"]) == (maker.id, admin.id, 50_000, "draft")
    assert client.get(f"{BASE}/invites/{iid}", headers=auth(admin)).json()["payment_set_up"] is True


def test_a_free_pilot_makes_no_deal(client, lab, monkeypatch):
    monkeypatch.setenv("AGORA_FEATURE_ESCROW", "ga")
    _maker, admin, _m, _g, accept = lab
    _pid, iid, out = accept(free_access=True)
    assert out["escrow_deal_id"] is None
    assert client.get(f"{BASE}/invites/{iid}", headers=auth(admin)).json()["payment_set_up"] is None


def test_a_hidden_invite_does_not_shorten_the_page(client, db, make_user, lab):
    _maker, admin, _m, g, _ = lab
    makers = [make_user(f"M{i}") for i in range(5)]
    for m in makers:
        p = PMPilot(maker_id=m.id, title="T", tool_description="d", status="open")
        db.add(p)
        db.flush()
        db.add(PMInvite(pilot_id=p.id, group_id=g.id, created_at=utcnow()))
    moderation.block(db, admin.id, makers[3].id)
    db.commit()
    pages = [client.get(f"{BASE}/inbox?limit=2&offset={o}", headers=auth(admin)).json() for o in (0, 2, 4)]
    assert [len(p) for p in pages] == [2, 2, 0]
    assert len({i["invite_id"] for p in pages for i in p}) == 4
