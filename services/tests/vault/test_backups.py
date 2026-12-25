"""A backup is never destroyed by accident, trusted contacts get pieces only for keys the owner saw, and a proof file is
checked against Agora's own record."""
from __future__ import annotations

import os
import time
from datetime import timedelta

from agora.core.ids import utcnow
from agora.modules.vault import keys, protocol, service
from agora.modules.vault import recovery_protocol as rp
from agora.modules.vault.models import VaultBackup, VaultShare
from tests.conftest import auth

from .test_recovery import _member, _setup, env  # noqa: F401

URL = "/v1/vault/keys/me/backup"


def _stale(user, minutes=60):
    return {"Authorization": f"Bearer dev:{user.id}::at={int(time.time()) - minutes * 60}"}


def _new_key(client, user, old_pub):
    priv, pub = protocol.generate_keypair()
    r = client.put("/v1/vault/keys/me", json={"public_key": pub, "expected_fingerprint": keys.fingerprint(old_pub)}, headers=auth(user))
    assert r.status_code == 200, r.text
    return priv, pub


def _backup(user, pub, key=None):
    key = key or os.urandom(32)
    return key, {**rp.encrypt_backup(key, user.id, {"v": 1, "vault": {"public_key": pub}}), "key_fingerprint": keys.fingerprint(pub)}


def test_replacing_needs_the_old_check_and_a_recent_sign_in(client, make_user):
    u, _, pub = _member(client, make_user)
    _, a = _backup(u, pub)
    _, b = _backup(u, pub)
    assert client.put(URL, json=a, headers=_stale(u)).status_code == 200  # the first one takes nothing away
    assert client.put(URL, json=b, headers=auth(u)).status_code == 409
    ok = {**b, "expected_key_check": a["key_check"]}
    assert client.put(URL, json=ok, headers=_stale(u)).json()["detail"]["code"] == "reauth_required"
    assert client.get(URL, headers=_stale(u)).json()["can_change"] is False
    for path in (URL, URL + "/previous"):
        assert client.delete(path, headers=_stale(u)).status_code == 401
    assert client.get(URL, headers=auth(u)).json()["ciphertext"] == a["ciphertext"]
    r = client.put(URL, json=ok, headers=_stale(u, 12))  # writing the key down took a while
    assert r.status_code == 200 and r.json()["previous"] == []  # same vault key: the old recovery key stops working
    assert client.put(URL, json=ok, headers=auth(u)).status_code == 200  # sent twice


def test_the_backup_of_an_earlier_vault_key_is_kept(client, make_user):
    u, _, pub_a = _member(client, make_user)
    key_a, a = _backup(u, pub_a)
    client.put(URL, json=a, headers=auth(u))
    _, pub_b = _new_key(client, u, pub_a)
    _, b = _backup(u, pub_b)
    got = client.put(URL, json={**b, "expected_key_check": a["key_check"]}, headers=auth(u)).json()
    [old] = got["previous"]
    assert old["key_fingerprint"] == keys.fingerprint(pub_a) and got["key_fingerprint"] == keys.fingerprint(pub_b)
    assert rp.decrypt_backup(key_a, u.id, old)["vault"]["public_key"] == pub_a
    # a second recovery key for B replaces B's, not A's
    _, b2 = _backup(u, pub_b)
    got = client.put(URL, json={**b2, "expected_key_check": b["key_check"]}, headers=auth(u)).json()
    assert [p["key_check"] for p in got["previous"]] == [a["key_check"]]
    # only on purpose
    assert client.delete(URL + "/previous", headers=auth(u)).json() == {"deleted": True}
    got = client.get(URL, headers=auth(u)).json()
    assert got["previous"] == [] and got["key_check"] == b2["key_check"] and got["key_fingerprint"] == keys.fingerprint(pub_b)
    assert client.delete(URL + "/previous", headers=auth(u)).json() == {"deleted": False}


def test_a_backup_without_a_fingerprint_is_matched_by_date(db, client, make_user):
    u, _, pub_a = _member(client, make_user)
    _, a = _backup(u, pub_a)
    a.pop("key_fingerprint")
    client.put(URL, json=a, headers=auth(u))
    row = db.query(VaultBackup).one()
    row.key_fingerprint = None  # as saved by an earlier version
    db.commit()
    _, pub_b = _new_key(client, u, pub_a)
    _new_key(client, u, pub_b)
    assert client.get(URL, headers=auth(u)).json()["key_fingerprint"] == keys.fingerprint(pub_a)


def test_too_many_earlier_backups_are_refused_not_dropped(client, make_user):
    u, _, pub = _member(client, make_user)
    _, cur = _backup(u, pub)
    client.put(URL, json=cur, headers=auth(u))
    for i in range(6):
        _, nxt = _backup(u, protocol.generate_keypair()[1])
        r = client.put(URL, json={**nxt, "expected_key_check": cur["key_check"]}, headers=auth(u))
        assert r.status_code == (200 if i < 5 else 409)
        cur = nxt if i < 5 else cur
    assert len(client.get(URL, headers=auth(u)).json()["previous"]) == 5


def test_a_piece_for_a_changed_key_needs_a_yes_and_stops_counting(db, client, make_user, env):  # noqa: F811
    owner, contacts, _key, _bundle, payload = _setup(client, make_user, env)
    put = lambda body: client.put("/v1/vault/recovery/contacts", json=body, headers=auth(owner))
    c, _, old = contacts[0]
    _, pub = _new_key(client, c, old)
    assert put(payload).status_code == 409  # wrapped to the key the owner loaded before
    s0 = {**payload["shares"][0], "envelope": protocol.wrap_key(b"x", pub), "recipient_fingerprint": keys.fingerprint(pub)}
    fresh = {**payload, "shares": [s0, *payload["shares"][1:]]}
    assert "recently" in put(fresh).json()["detail"]
    s0["acknowledge_key_change"] = True
    r = put(fresh)
    assert r.status_code == 200 and all(x["can_help"] and not x["key_changed"] for x in r.json()["contacts"])
    missing = {**payload, "shares": [{k: v for k, v in s.items() if k != "recipient_fingerprint"} for s in payload["shares"]]}
    assert put(missing).status_code == 422
    _new_key(client, c, pub)
    got = {x["contact_id"]: x for x in client.get("/v1/vault/recovery/contacts", headers=auth(owner)).json()["contacts"]}
    assert got[c.id]["key_changed"] and not got[c.id]["can_help"]
    assert sum(x["can_help"] for x in got.values()) == 2


def test_proof_files_are_checked_against_the_record(client, make_user):
    u, _, pub = _member(client, make_user)
    body, _ = protocol.encrypt_entry(b"idea", pub)
    e = client.post("/v1/vault/entries", json=body, headers=auth(u)).json()
    d = next(p for p in client.get(f"/v1/vault/entries/{e['id']}/proof", headers=auth(u)).json()["proofs"]
             if p["method"] == "local_chain")["data"]
    ask = {"seal_id": d["seal_id"], "sha256": d["sha256"], "at": d["at"], "entry_hash": d["entry_hash"]}
    check = lambda b: client.post("/v1/vault/proofs/check", json=b, headers=auth(make_user())).json()
    assert check(ask) == {"recorded": True, "at": d["at"], "outside": "none"}  # anybody who was given the file
    for change in ({"at": "2001-01-01T00:00:00+00:00"}, {"seal_id": "x"}, {"entry_hash": "0" * 64}, {"sha256": "0" * 64}):
        assert check({**ask, **change}) == {"recorded": False, "at": None, "outside": "none"}
    assert client.post("/v1/vault/proofs/check", json=ask).status_code == 401


def test_keys_of_ended_shares_are_forgotten(db, make_user):
    u = make_user()
    for i, (ends, stopped) in enumerate([(1, None), (-1, None), (1, utcnow())]):
        db.add(VaultShare(entry_id=f"e{i}", owner_id=u.id, recipient_id="r", wrapped_key={"v": 1}, watermark_id="w",
                          expires_at=utcnow() + timedelta(days=ends), revoked_at=stopped))
    db.commit()
    assert service.forget_dead_keys(db) == 2 and service.forget_dead_keys(db) == 0
    db.expire_all()
    assert [s.wrapped_key for s in db.query(VaultShare).order_by(VaultShare.entry_id)] == [{"v": 1}, {}, {}]

