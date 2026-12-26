"""An answer that gets lost on the way: sending the same thing again is never an error and never does it twice. And the way
back in is only changed by somebody who signed in recently, and never quietly."""
from __future__ import annotations

import os
from datetime import timedelta

from agora.core.ids import utcnow
from agora.modules.vault import protocol, recovery
from agora.modules.vault import recovery_protocol as rp
from agora.modules.vault.models import VaultKeyHistory, VaultRecoveryRequest, VaultShare
from tests.conftest import auth

from .test_backups import URL, _backup, _stale
from .test_recovery import _member, _setup, env  # noqa: F401
from .test_sharing import w  # noqa: F401

CONTACTS = "/v1/vault/recovery/contacts"
REQUESTS = "/v1/vault/recovery/requests"


def _told(env, user):  # noqa: F811
    return sum(k == "security.vault_recovery_changed" and u == user.id for u, k, _ in env["notes"])


def test_trusted_contacts_need_a_recent_sign_in_and_the_owner_is_told(client, make_user, env):  # noqa: F811
    owner, _, _, _, payload = _setup(client, make_user, env)
    old = _stale(owner)
    assert client.get(CONTACTS, headers=old).json()["can_change"] is False
    r = client.put(CONTACTS, json=payload, headers=old)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "reauth_required"
    assert client.get(CONTACTS, headers=auth(owner)).json() == {
        "threshold": None, "contacts": [], "matches_backup": False, "updated_at": None, "can_change": True}
    assert client.put(CONTACTS, json=payload, headers=_stale(owner, 12)).status_code == 200  # comparing numbers took a while
    assert _told(env, owner) == 1
    assert client.delete(CONTACTS, headers=old).status_code == 401
    assert len(client.get(CONTACTS, headers=auth(owner)).json()["contacts"]) == 3
    assert client.put(CONTACTS, json=payload, headers=auth(owner)).status_code == 200  # pieces could be useless now: say so
    assert _told(env, owner) == 2
    for _ in range(2):
        assert client.delete(CONTACTS, headers=auth(owner)).status_code == 200
    assert _told(env, owner) == 3


def test_a_replaced_recovery_key_stops_working_without_a_key_history(db, client, make_user):
    u, _, pub = _member(client, make_user)
    db.query(VaultKeyHistory).delete()  # a key registered before the history was kept
    db.commit()
    _, first = _backup(u, pub)
    first.pop("key_fingerprint")
    assert client.put(URL, json=first, headers=auth(u)).status_code == 200
    _, new = _backup(u, pub)
    r = client.put(URL, json={**new, "expected_key_check": first["key_check"]}, headers=auth(u))
    assert r.status_code == 200 and r.json()["previous"] == []


def test_without_a_history_a_later_key_still_keeps_the_old_backup(db, client, make_user):
    from .test_backups import _new_key

    u, _, pub = _member(client, make_user)
    _, first = _backup(u, pub)
    first.pop("key_fingerprint")
    client.put(URL, json=first, headers=auth(u))
    _, pub2 = _new_key(client, u, pub)
    db.query(VaultKeyHistory).delete()
    db.commit()
    _, new = _backup(u, pub2)
    r = client.put(URL, json={**new, "expected_key_check": first["key_check"]}, headers=auth(u))
    assert [p["key_check"] for p in r.json()["previous"]] == [first["key_check"]]


def test_the_same_new_recovery_key_can_be_sent_twice(client, make_user):
    u, _, pub = _member(client, make_user)
    _, first = _backup(u, pub)
    client.put(URL, json=first, headers=auth(u))
    new = {**_backup(u, pub)[1], "expected_key_check": first["key_check"]}
    assert client.put(URL, json=new, headers=auth(u)).status_code == 200
    r = client.put(URL, json=new, headers=_stale(u))  # also much later: it is saved, whatever the sign-in
    assert r.status_code == 200 and r.json()["key_check"] == new["key_check"] and r.json()["previous"] == []


def test_recovery_answers_can_be_sent_twice(db, client, make_user, env):  # noqa: F811
    owner, contacts, _, _, payload = _setup(client, make_user, env)
    client.put(CONTACTS, json=payload, headers=auth(owner))
    _, temp = protocol.generate_keypair()
    rid = client.post(REQUESTS, json={"temp_public_key": temp}, headers=auth(owner)).json()["id"]
    a, b, c = (auth(x[0]) for x in contacts)
    env["notes"].clear()
    piece = {"envelope": protocol.wrap_key(b"piece", temp)}
    for _ in range(2):
        assert client.post(f"{REQUESTS}/{rid}/approve", json=piece, headers=a).status_code == 200
        assert client.post(f"{REQUESTS}/{rid}/decline", headers=b).status_code == 200
    assert client.post(f"{REQUESTS}/{rid}/decline", headers=a).status_code == 409  # another answer is not a retry
    assert client.post(f"{REQUESTS}/{rid}/approve", json={"envelope": protocol.wrap_key(b"piece", temp)}, headers=a).status_code == 409
    assert len(env["notes"]) == 2
    client.post(f"{REQUESTS}/{rid}/approve", json=piece, headers=c)
    db.expire_all()
    r = db.get(VaultRecoveryRequest, rid)
    r.release_at = utcnow() - timedelta(minutes=1)
    db.commit()
    for _ in range(2):
        assert client.post(f"{REQUESTS}/{rid}/complete", headers=auth(owner)).status_code == 200
    assert client.post(f"{REQUESTS}/{rid}/cancel", headers=auth(owner)).status_code == 409
    rid = client.post(REQUESTS, json={"temp_public_key": temp}, headers=auth(owner)).json()["id"]
    for _ in range(2):
        assert client.post(f"{REQUESTS}/{rid}/cancel", headers=auth(owner)).status_code == 200


def test_a_request_past_its_time_releases_nothing_without_the_job(client, make_user, env):  # noqa: F811
    owner, contacts, _, _, payload = _setup(client, make_user, env)
    client.put(CONTACTS, json=payload, headers=auth(owner))
    _, temp = protocol.generate_keypair()
    rid = client.post(REQUESTS, json={"temp_public_key": temp}, headers=auth(owner)).json()["id"]
    piece = {"envelope": protocol.wrap_key(b"piece", temp)}
    assert client.post(f"{REQUESTS}/{rid}/approve", json=piece, headers=auth(contacts[0][0])).status_code == 200
    env["shift"] = timedelta(days=60)
    r = client.get(f"{REQUESTS}/{rid}", headers=auth(owner)).json()
    assert r["status"] == "expired" and piece["envelope"]["ct"] not in str(r)
    assert client.post(f"{REQUESTS}/{rid}/approve", json=piece, headers=auth(contacts[1][0])).status_code == 409


def test_released_needs_an_end_that_has_not_come(monkeypatch):
    now = utcnow()
    r = VaultRecoveryRequest(status="open", release_at=now - timedelta(days=2), expires_at=now + timedelta(days=1))
    assert recovery.released(r)
    r.expires_at = now - timedelta(minutes=1)
    assert not recovery.released(r)


def test_the_same_share_sent_twice_is_one_share(w):  # noqa: F811
    key = protocol.wrap_key(w.k, w.fpub)
    first, again = w.share(wrapped_key=key), w.share(wrapped_key=key)
    assert first.status_code == again.status_code and first.json()["id"] == again.json()["id"]
    assert w.db.query(VaultShare).count() == 1
    assert w.share().json()["id"] != first.json()["id"]  # sharing again replaces it
    w.client.post(f"/v1/vault/shares/{first.json()['id']}/revoke", headers=auth(w.owner))
    assert w.share(wrapped_key=key).json()["id"] != first.json()["id"]  # one that ended does not come back


def test_a_new_backup_is_no_retry(client, make_user):
    u, _, pub = _member(client, make_user)
    _, first = _backup(u, pub)
    client.put(URL, json=first, headers=auth(u))
    again = rp.encrypt_backup(os.urandom(32), u.id, {"v": 1})
    assert client.put(URL, json=again, headers=auth(u)).status_code == 409
