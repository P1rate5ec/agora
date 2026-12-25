"""Keys, signatures and the verdict on a copy somebody was given."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta

import pytest

from agora.core import events
from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.modules.passport import api, service, signing
from tests.conftest import auth

from .helpers import V, mkagent

SEED_A, SEED_B = (base64.b64encode(bytes([n]) * 32).decode() for n in (1, 2))


@pytest.fixture
def seed(monkeypatch):
    monkeypatch.setenv(signing.SEED_ENV, SEED_A)


def production(monkeypatch):
    monkeypatch.setattr(get_settings(), "env", "production")


def check(client, doc):
    r = client.post(f"{V}/verify", json={"passport": doc})
    assert r.status_code == 200, r.text
    return r.json()


def resign(doc, **changes):
    out = {**doc, **changes}
    out["signature"] = signing.sign(out)
    return out


def test_production_refuses_to_sign_without_a_key(client, make_user, monkeypatch):
    a = mkagent(client, make_user())
    production(monkeypatch)
    for r in (client.get(f"{V}/{a['id']}"), client.get(f"{V}/keys"), client.get(f"{V}/{a['id']}?format=html")):
        assert r.status_code == 503 and "signing is not set up" in r.json()["detail"]
    monkeypatch.setenv(signing.SEED_ENV, SEED_A)
    assert client.get(f"{V}/{a['id']}").json()["signature"]["ephemeral"] is False


@pytest.mark.parametrize("env,value", [(signing.SEED_ENV, "not base64!"), (signing.SEED_ENV, base64.b64encode(b"short").decode()),
                                       (signing.HMAC_ENV, "too-short")])
def test_a_broken_key_is_an_outage_not_a_crash_or_a_weak_signature(client, make_user, monkeypatch, env, value):
    a = mkagent(client, make_user())
    monkeypatch.setenv(env, value)
    assert client.get(f"{V}/{a['id']}").status_code == 503


def test_rotation_keeps_old_copies_checkable_until_the_old_key_is_dropped(client, make_user, monkeypatch, seed):
    a = mkagent(client, make_user())
    old, old_key = client.get(f"{V}/{a['id']}").json(), client.get(f"{V}/keys").json()
    monkeypatch.setenv(signing.SEED_ENV, SEED_B)
    assert check(client, old)["verdict"] == "unknown_key"
    monkeypatch.setenv(signing.PREVIOUS_ENV, f"garbage, {old_key['public_key']}")
    assert check(client, old)["verdict"] == "valid"
    keys = client.get(f"{V}/keys").json()
    assert keys["key_id"] != old_key["key_id"]
    assert [(k["key_id"], k["status"]) for k in keys["keys"]] == [(keys["key_id"], "current"), (old_key["key_id"], "retired")]
    assert client.get(f"{V}/{a['id']}").json()["signature"]["key_id"] == keys["key_id"]


def test_canonical_form_has_one_reading():
    a = signing.canonical({"b": 1, "a": {"z": "\u00e9", "y": [1, 2]}, "signature": {"x": 1}})
    assert a == '{"a":{"y":[1,2],"z":"\u00e9"},"b":1}'.encode()
    for bad in ({"a": float("nan")}, {"a": utcnow()}):
        with pytest.raises((ValueError, TypeError)):
            signing.canonical(bad)


def test_altered_copies_and_junk(client, make_user, seed):
    a = mkagent(client, make_user())
    doc = client.get(f"{V}/{a['id']}").json()
    good = check(client, doc)
    assert good["valid"] and good["card"]["name"] == "Scout" and good["changed"] == [] and not good["test_key"]
    for changed in ({**doc, "name": "Other"}, {**doc, "extra": 1}, {k: v for k, v in doc.items() if k != "notice"},
                    {**doc, "valid_until": "2999-01-01T00:00:00+00:00"}):
        out = check(client, changed)
        assert out["verdict"] == "altered" and not out["valid"] and out["card"] is None
    sig = doc["signature"]
    for s in (None, "x", {}, {"value": 3}, {**sig, "value": "***"}, {**sig, "alg": "none"}, {**sig, "value": "\ud800"}):
        if s != {**sig, "value": "\ud800"}:
            assert check(client, {**doc, "signature": s})["verdict"] == "not_a_passport"
        else:
            assert signing.check({**doc, "signature": s}) == "malformed"
    assert signing.check({**doc, "name": "\ud800"}) == "malformed"  # not encodable: an answer, not a 500
    assert check(client, {**doc, "signature": {**sig, "key_id": "0" * 16}})["verdict"] == "unknown_key"
    assert check(client, {**doc, "signature": {**sig, "alg": "HS256"}})["verdict"] == "unknown_key"
    assert check(client, {})["verdict"] == "not_a_passport"
    assert check(client, resign({"hello": "world"}))["verdict"] == "not_a_passport"


def test_expired_copy(client, make_user, seed):
    a = mkagent(client, make_user())
    doc = client.get(f"{V}/{a['id']}").json()
    assert datetime.fromisoformat(doc["valid_until"]) - datetime.fromisoformat(doc["issued_at"]) == timedelta(hours=24)
    past = utcnow() - timedelta(hours=25)
    old = resign(doc, issued_at=past.isoformat(), valid_until=(past + timedelta(hours=24)).isoformat())
    out = check(client, old)
    assert out["verdict"] == "expired" and not out["valid"] and out["signature_ok"]
    future = utcnow() + timedelta(days=30)
    assert check(client, resign(doc, issued_at=future.isoformat(), valid_until=(future + timedelta(hours=24)).isoformat()))["verdict"] == "expired"


def test_withdraw_kills_the_page_and_every_copy_for_good(client, db, make_user, seed):
    o, other = make_user(), make_user()
    a = mkagent(client, o)
    copy = client.get(f"{V}/{a['id']}").json()
    url = f"{V}/agents/{a['id']}"
    assert client.post(f"{url}/withdraw", headers=auth(other)).status_code == 404
    assert client.post(f"{url}/withdraw", headers=auth(a["user_id"])).status_code == 403  # the agent itself
    assert client.post(f"{url}/withdraw", headers=auth(o)).json()["state"] == "withdrawn"
    gone, missing = client.get(f"{V}/{a['id']}"), client.get(f"{V}/nope")
    assert (gone.status_code, gone.json()) == (missing.status_code, missing.json()) == (404, {"detail": "agent not found"})
    assert check(client, copy)["verdict"] == "withdrawn"
    assert api.verify_passport(copy) and not api.verify_passport(copy, db)
    assert client.get(f"{url}/preview", headers=auth(o)).json()["passport"]["name"] == "Scout"  # the owner still sees it
    assert client.post(f"{url}/share", headers=auth(o)).json()["state"] == "shared"
    assert check(client, copy)["verdict"] == "withdrawn"
    assert check(client, client.get(f"{V}/{a['id']}").json())["valid"]


def test_stopped_agent(client, make_user, seed):
    o = make_user()
    a = mkagent(client, o, scopes=["groups.read"])
    copy = client.get(f"{V}/{a['id']}").json()
    client.delete(f"/v1/byoagent/agents/{a['id']}", headers=auth(o))
    assert check(client, copy)["verdict"] == "stopped"
    now = client.get(f"{V}/{a['id']}").json()
    assert now["status"] == "revoked" and now["permissions"]["scopes"] == []
    assert "has been stopped" in client.get(f"{V}/{a['id']}?format=html").text
    assert client.post(f"{V}/agents/{a['id']}/share", headers=auth(o)).status_code == 409


@pytest.mark.parametrize("status", ["banned", "deactivated", "pending"])
def test_owner_who_is_away_pauses_the_agent(client, db, make_user, seed, status):
    o = make_user()
    a = mkagent(client, o)
    copy = client.get(f"{V}/{a['id']}").json()
    o.status = status
    db.commit()
    assert client.get(f"{V}/{a['id']}").json()["status"] == "paused"
    assert check(client, copy)["verdict"] == "stopped"


def test_deleted_owner_leaves_no_passport(client, db, make_user, seed):
    o = make_user("Gone Person")
    a = mkagent(client, o)
    copy = client.get(f"{V}/{a['id']}").json()
    o.status = "deleted"
    db.commit()
    events.publish(db, "user.deleted", {"user_id": o.id})
    db.commit()
    assert client.get(f"{V}/{a['id']}").status_code == 404
    assert check(client, copy)["verdict"] == "withdrawn"


def test_a_real_copy_says_what_changed_since(client, db, make_user, seed):
    o = make_user()
    a = mkagent(client, o, scopes=["groups.read"])
    copy = client.get(f"{V}/{a['id']}").json()
    client.post(f"/v1/byoagent/agents/{a['id']}/tokens", json={"scopes": ["groups.post"]}, headers=auth(o))
    api.record_test(db, a["id"], "exam", "Basics", "FAIL")
    db.commit()
    out = check(client, copy)
    assert out["valid"] and out["changed"] == ["permissions", "tests_failed"]


def test_dev_key_is_named_as_such(client, make_user):
    a = mkagent(client, make_user())
    assert check(client, client.get(f"{V}/{a['id']}").json())["test_key"] is True
    assert "throw-away key" in client.get(f"{V}/{a['id']}?format=html").text


def test_failed_tests_are_never_listed_as_passed(client, db, make_user):
    a = mkagent(client, make_user())
    api.record_test(db, a["id"], "exam", "Good one", "pass", agent_version="v2")
    api.record_test(db, a["id"], "exam", "Bad one", "Failed")
    db.commit()
    doc = service.build_passport(db, a["id"])
    assert [t["name"] for t in doc["tests_passed"]] == ["Good one"] and doc["tests_passed"][0]["agent_version"] == "v2"
    assert [t["name"] for t in doc["tests_failed"]] == ["Bad one"]
