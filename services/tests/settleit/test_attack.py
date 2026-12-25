"""What one party could do to the other: swap words under a signature, keep inviting after a no, publish alone."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core.ids import utcnow
from agora.modules.moderation.models import Report
from agora.modules.settleit.models import SIDispute
from tests.conftest import auth
from tests.settleit.test_lifecycle import BASE, CLAIM, invite, post, running, see, trio  # noqa: F401
from tests.settleit.test_settleit import TEST


def negotiated(client, a, b):
    did = invite(client, a, b)
    post(client, did, "respond", b, {"accept": True})
    for u in (a, b):
        client.put(f"{BASE}/{did}/claim", json=CLAIM, headers=auth(u))
    assert post(client, did, "tests", a, TEST).status_code < 300
    return did


def resulted(client, a, b, runner):
    did = running(client, a, b, runner)
    body = {"outcome": "a_supported", "observations": "A was higher", "evidence_url": "https://example.org/data"}
    assert post(client, did, "result", runner, body).status_code < 300
    for u in (a, b):
        assert post(client, did, "result/answer", u, {"verdict": "acknowledged"}).status_code == 200
    return did


def test_a_claim_changed_after_reading_cannot_be_signed(client, trio):  # noqa: F811
    a, b, _ = trio
    did = negotiated(client, a, b)
    shown = see(client, did, b)["page"]["proposed_test"]
    client.put(f"{BASE}/{did}/claim", json={**CLAIM, "claim": "something else entirely"}, headers=auth(a))
    now = see(client, did, b)["page"]["proposed_test"]
    assert now["agreement"] != shown["agreement"]
    r = post(client, did, "sign", b, {"version": now["version"], "agreement": shown["agreement"]})
    assert r.status_code == 409 and "claim changed" in r.json()["detail"]
    for u in (a, b):
        assert post(client, did, "sign", u, {"version": now["version"], "agreement": now["agreement"]}).status_code == 200
    assert see(client, did, a)["status"] == "sealed"
    # the sealed hash is exactly what both signed
    assert see(client, did, a)["page"]["agreed_test"]["sealed_sha256"] == now["agreement"]


def test_a_no_is_respected_for_a_month(client, trio, db):  # noqa: F811
    a, b, _ = trio
    did = invite(client, a, b)
    post(client, did, "respond", b, {"accept": False})
    again = {"other_user_id": b.id, "topic": "a different topic"}
    assert client.post(BASE, json=again, headers=auth(a)).status_code == 409
    assert client.post(BASE, json={**again, "other_user_id": a.id}, headers=auth(b)).status_code == 201  # they may ask
    db.expire_all()
    db.get(SIDispute, did).updated_at = utcnow() - timedelta(days=31)
    db.commit()
    assert client.post(BASE, json=again, headers=auth(a)).status_code == 201


@pytest.fixture
def public(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_SETTLEIT_PUBLISH", "1")


def publish(client, did, u, on=True):
    return client.put(f"{BASE}/{did}/publish", json={"publish": on}, headers=auth(u))


def test_a_record_is_public_only_with_exactly_both(client, trio, db, public, make_user):  # noqa: F811
    a, b, lab = trio
    reader = make_user("Reader")
    did = resulted(client, a, b, lab)
    url = f"/v1/settleit/public/{did}"
    assert publish(client, did, a).status_code == 200
    db.expire_all()
    for consent in ([a.id], [a.id, a.id], [a.id, "someone-else"], ["someone-else", "another"]):
        db.get(SIDispute, did).publish_consent = consent
        db.commit()
        assert client.get(url, headers=auth(reader)).status_code == 404, consent
    db.get(SIDispute, did).publish_consent = [a.id, b.id]
    db.commit()
    page = client.get(url, headers=auth(reader)).json()
    assert page["claims_and_predictions"]["A"]["claim"] == "X causes Y"


def test_report_and_staff_take_down(client, trio, db, public, make_user):  # noqa: F811
    a, b, lab = trio
    reader, staff = make_user("Reader"), make_user("Staff")
    did = resulted(client, a, b, lab)
    report, queue = f"/v1/settleit/reports/{did}", "/v1/settleit/moderation/reported"
    say, mod = {"details": "this names a private person"}, auth(staff, "moderator")
    assert client.post(report, json=say, headers=auth(reader)).status_code == 404  # not public: nothing to see
    assert client.post(report, json=say, headers=auth(a)).status_code == 201
    assert client.get(queue, headers=mod).json() == []  # unpublished words are not laid out for all staff
    for u in (a, b):
        publish(client, did, u)
    for _ in range(3):
        assert client.post(report, json=say, headers=auth(reader)).status_code == 201
    (row,) = client.get(queue, headers=mod).json()
    assert row["id"] == did and row["reports"] == 2 and reader.id not in str(row)
    assert len(db.scalars(select(Report)).all()) == 2
    assert client.get(queue, headers=auth(reader)).status_code == 403
    act = f"/v1/settleit/moderation/{did}"
    assert client.post(act, json={"action": "take_down"}, headers=auth(a)).status_code == 403
    assert client.post(act, json={"action": "take_down", "reason": "private person"}, headers=mod).json()["published"] is False
    assert client.get(f"/v1/settleit/public/{did}", headers=auth(reader)).status_code == 404
    assert publish(client, did, a).status_code == 409  # consent cannot put it back
    mine = see(client, did, a)
    assert mine["page"]["taken_down"] and "publish" not in mine["actions"] and mine["page"]["result"]
    assert client.get(queue, headers=mod).json() == []
