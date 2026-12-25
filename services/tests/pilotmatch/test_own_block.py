"""The maker's own block never changes how many labs were invited: it would name the lab and who runs it."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from agora.core.ids import utcnow
from agora.modules.notifications.models import NotificationItem
from agora.modules.pilotmatch import upkeep
from agora.modules.pilotmatch.models import PMInvite
from tests.conftest import auth
from tests.pilotmatch.test_privacy_and_pages import lab  # noqa: F401

URL = "/v1/pilotmatch"


@pytest.fixture()
def pilot(client, db, lab):  # noqa: F811
    maker, admin, _member, _g, _accept = lab
    db.execute(text("DELETE FROM pilotmatch_invites"))
    db.execute(text("UPDATE pilotmatch_optins SET monthly_cap=10"))
    db.commit()

    def make() -> str:
        p = client.post(f"{URL}/pilots", headers=auth(maker), json={
            "title": "Picker", "tool_description": "cryo particles", "field": "structural biology"}).json()
        assert client.post(f"{URL}/pilots/{p['id']}/open", headers=auth(maker)).status_code == 200
        return p["id"]

    return maker, admin, make


def _counts(client, maker, pid):
    return client.get(f"{URL}/pilots/{pid}", headers=auth(maker)).json()["counts"]


def test_the_invited_count_is_the_same_and_the_lab_hears_nothing(client, db, pilot):
    maker, admin, make = pilot
    assert _counts(client, maker, make())["invited"] == 1
    told = db.query(NotificationItem).filter_by(user_id=admin.id, kind="pilotmatch.invite").count()
    client.post(f"/v1/moderation/blocks/{admin.id}", headers=auth(maker))
    pid = make()
    assert _counts(client, maker, pid)["invited"] == 1
    inv = db.query(PMInvite).filter_by(pilot_id=pid).one()
    assert inv.status == "withheld"
    client.delete(f"/v1/moderation/blocks/{admin.id}", headers=auth(maker))
    assert db.query(NotificationItem).filter_by(user_id=admin.id, kind="pilotmatch.invite").count() == told
    assert inv.id not in [i["invite_id"] for i in client.get(f"{URL}/inbox", headers=auth(admin)).json()]
    assert client.get(f"{URL}/invites/{inv.id}", headers=auth(admin)).status_code == 404
    assert client.post(f"{URL}/invites/{inv.id}/accept", headers=auth(admin), json={"accept_terms": True}).status_code == 404
    # it runs out like any other
    upkeep.tick(db, utcnow() + timedelta(days=15))
    db.commit()
    assert _counts(client, maker, pid)["expired"] == 1
    assert client.get(f"{URL}/invites/{inv.id}", headers=auth(admin)).status_code == 404


def test_an_invitation_older_than_two_weeks_cannot_be_accepted(client, db, pilot):
    maker, admin, make = pilot
    pid = make()
    inv = db.query(PMInvite).filter_by(pilot_id=pid).one()
    inv.created_at = utcnow() - timedelta(days=15)
    db.commit()
    assert client.post(f"{URL}/invites/{inv.id}/accept", headers=auth(admin), json={"accept_terms": True}).status_code == 409
    assert client.get(f"{URL}/invites/{inv.id}", headers=auth(admin)).json()["status"] == "expired"
    assert _counts(client, maker, pid) == {"invited": 0, "accepted": 0, "declined": 0, "completed": 0, "expired": 1}
