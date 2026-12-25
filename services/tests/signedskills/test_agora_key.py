"""Agora's signing key: stable, rotated without losing installs, and a clear refusal without one in production."""
from __future__ import annotations

import base64

import pytest

from agora.core.config import get_settings
from agora.modules.signedskills import agora_key, api, crypto
from agora.modules.signedskills.models import SSRevocation
from tests.conftest import auth
from tests.signedskills.helpers import URL, Signer, draft, install, publish, register, sign_and_test

OLD, NEW = base64.b64encode(b"o" * 32).decode(), base64.b64encode(b"n" * 32).decode()


@pytest.fixture
def production(monkeypatch):
    monkeypatch.delenv(agora_key.ENV_SEED, raising=False)
    monkeypatch.setattr(type(get_settings()), "is_production", property(lambda self: True))


def test_development_key_is_the_same_after_a_restart(monkeypatch):
    monkeypatch.delenv(agora_key.ENV_SEED, raising=False)
    assert agora_key.current_public_key() == agora_key.current_public_key()
    assert agora_key.info()["trusted"][0]["current"]


def test_rotation_keeps_installs_and_forgetting_the_old_key_is_visible(world, db, monkeypatch):
    author, _, rando, client = world
    monkeypatch.setenv(agora_key.ENV_SEED, OLD)
    old_pub = agora_key.current_public_key()
    _, v = publish(client, author)
    install(client, rando, v["version_id"], "agent", rando.id)
    monkeypatch.setenv(agora_key.ENV_SEED, NEW)
    # the old key was forgotten: paused with a reason, and staff can see it
    assert api.installed_skills(db, "agent", rando.id) == []
    row = client.get(f"{URL}/installs", headers=auth(rando)).json()[0]
    assert row["status"] == "paused" and "Agora" in row["why"]
    health = client.get(f"{URL}/key-health", headers=auth(author, "admin")).json()
    assert health["untrusted_key_ids_in_use"] == [crypto.key_id(old_pub)] and agora_key.check_health(db) == health
    # the usual rotation: the old public key stays listed
    monkeypatch.setenv(agora_key.ENV_PUBLIC, f" {old_pub}, not-a-key")
    assert len(api.installed_skills(db, "agent", rando.id)) == 1
    assert client.get(f"{URL}/key-health", headers=auth(author, "admin")).json()["untrusted_key_ids_in_use"] == []
    assert client.get(f"{URL}/key-health", headers=auth(author)).status_code == 403
    # an old key that is not trusted any more: running the tests again gets the new signature
    monkeypatch.delenv(agora_key.ENV_PUBLIC)
    client.post(f"{URL}/versions/{v['version_id']}/test", headers=auth(author))
    db.expire_all()
    assert len(api.installed_skills(db, "agent", rando.id)) == 1


def test_production_without_a_key_refuses_and_keeps_the_work(world, production, monkeypatch):
    author, _, _, client = world
    s = register(client, author)
    v = sign_and_test(client, author, s, draft(client, author))
    assert v["status"] == "draft" and [b["code"] for b in v["blockers"]] == ["signing_key_missing"]
    r = client.post(f"{URL}/versions/{v['version_id']}/publish", headers=auth(author))
    assert r.status_code == 503 and r.json()["detail"]["code"] == "signing_key_missing"
    assert client.get(f"{URL}/agora-key", headers=auth(author)).json()["ready"] is False
    assert client.get(f"{URL}/revocations/signed", headers=auth(author)).status_code == 503
    monkeypatch.setenv(agora_key.ENV_SEED, "not base64!")
    assert not agora_key.ready()
    monkeypatch.setenv(agora_key.ENV_SEED, NEW)
    assert client.post(f"{URL}/versions/{v['version_id']}/publish", headers=auth(author)).json()["status"] == "published"


def test_the_withdrawn_list_is_signed(world, db):
    author, _, rando, client = world
    _, v = publish(client, author)
    client.post(f"{URL}/versions/{v['version_id']}/revoke", json={"reason": "wrong units"}, headers=auth(author))
    r = client.get(f"{URL}/revocations/signed", headers=auth(rando)).json()
    msg = crypto.REVOCATIONS_DOMAIN + crypto.canonical(r["list"])
    assert crypto.verify_bytes(r["public_key"], r["signature"], msg) and r["public_key"] == agora_key.current_public_key()
    assert r["list"]["entries"][0] | {"revoked_at": ""} == {"version_id": v["version_id"], "sha256": v["sha256"], "code": "author", "revoked_at": ""}
    assert not crypto.verify_bytes(r["public_key"], r["signature"], crypto.REVOCATIONS_DOMAIN + crypto.canonical({**r["list"], "count": 0}))
    assert db.query(SSRevocation).count() == 1 and Signer().pub != r["public_key"]
