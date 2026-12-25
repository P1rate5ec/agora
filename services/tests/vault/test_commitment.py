"""Kimi H3: vault seals carry a salted, keyed commitment (no offline dictionary test); legacy rows stay flagged."""
import hashlib

import pytest
from sqlalchemy import select, text

from agora.modules.seal import api as seal_api
from agora.modules.seal.models import ChainEntry, Seal
from agora.modules.vault import protocol, service
from agora.modules.vault.models import VaultEntry
from tests.conftest import auth

GUESS = b"yes"  # low-entropy content: exactly what an unkeyed hash would leak


def _owner(client, make_user):
    u = make_user()
    priv, pub = protocol.generate_keypair()
    assert client.put("/v1/vault/keys/me", json={"public_key": pub}, headers=auth(u)).status_code == 200
    return u, priv, pub


def test_v2_entry_has_no_dictionary_testable_digest(client, db, make_user):
    u, _priv, pub = _owner(client, make_user)
    body, k = protocol.encrypt_entry_v2(GUESS, pub, title="t")
    r = client.post("/v1/vault/entries", json=body, headers=auth(u))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["commit_alg"] == protocol.COMMIT_V2 and out["commitment_legacy"] is False
    plain = hashlib.sha256(GUESS).hexdigest()
    seal = db.get(Seal, out["seal_id"])
    stored = {seal.sha256, *db.scalars(select(ChainEntry.sha256).where(ChainEntry.seal_id == seal.id))}
    stored.add(db.get(VaultEntry, out["id"]).sha256)
    assert plain not in stored  # the anyone-can-guess digest is nowhere on the server
    assert seal.meta["commit_alg"] == protocol.COMMIT_V2
    # the owner (or a recipient holding K) recovers the salt and can prove the content; the seal still verifies
    salt = protocol.b64d(protocol.decrypt_meta(body["encrypted_meta"], k)["commit_salt"])
    assert protocol.decrypt_meta(body["encrypted_meta"], k)["title"] == "t"
    assert protocol.verify_commitment(out["sha256"], GUESS, salt)
    assert seal_api.verify_hash(db, seal.id, protocol.commitment(GUESS, salt))
    assert not protocol.verify_commitment(out["sha256"], b"no", salt)
    assert not protocol.verify_commitment(out["sha256"], GUESS, b"\0" * 32)  # wrong salt = no proof
    assert not protocol.verify_commitment(out["sha256"], GUESS, salt[:16])
    proof = client.get(f"/v1/vault/entries/{out['id']}/proof", headers=auth(u)).json()
    assert proof["sha256"] == out["sha256"] and proof["commitment"]["commit_alg"] == protocol.COMMIT_V2
    assert "commit_salt" in proof["commitment"]["how_to_verify"]


def test_equal_plaintexts_give_unrelated_commitments(make_user):
    _, pub = protocol.generate_keypair()
    a, _ = protocol.encrypt_entry_v2(GUESS, pub)
    b, _ = protocol.encrypt_entry_v2(GUESS, pub)
    assert a["sha256"] != b["sha256"]


def test_deleting_a_v2_entry_leaves_only_the_keyed_commitment(client, db, make_user):
    u, _priv, pub = _owner(client, make_user)
    body, _k = protocol.encrypt_entry_v2(GUESS, pub)
    out = client.post("/v1/vault/entries", json=body, headers=auth(u)).json()
    assert client.delete(f"/v1/vault/entries/{out['id']}", headers=auth(u)).status_code == 200
    assert db.get(VaultEntry, out["id"]) is None
    seal = db.get(Seal, out["seal_id"])
    assert seal is not None and seal.sha256 == out["sha256"] != hashlib.sha256(GUESS).hexdigest()


def test_new_legacy_seals_are_refused_by_default(client, db, make_user):
    u, _priv, pub = _owner(client, make_user)
    body, _k = protocol.encrypt_entry_legacy(GUESS, pub)  # an app version from before v2
    r = client.post("/v1/vault/entries", json=body, headers=auth(u))
    assert r.status_code == 422 and "update the app" in r.json()["detail"]
    assert hashlib.sha256(GUESS).hexdigest() not in set(db.scalars(select(Seal.sha256)))  # nothing was sealed
    assert db.scalars(select(VaultEntry)).all() == []


def test_default_is_the_salted_commitment(client, make_user):
    u, _priv, pub = _owner(client, make_user)
    body, _k = protocol.encrypt_entry(GUESS, pub)  # the reference client is v2 now
    assert body["commit_alg"] == protocol.COMMIT_V2
    sent = {k: v for k, v in body.items() if k != "commit_alg"}  # a client that sends no commit_alg gets v2 rules
    out = client.post("/v1/vault/entries", json=sent, headers=auth(u)).json()
    assert out["commit_alg"] == protocol.COMMIT_V2 and out["commitment_legacy"] is False
    sent.pop("encrypted_meta")
    assert client.post("/v1/vault/entries", json=sent, headers=auth(u)).status_code == 422  # no salt, no entry


def test_compatibility_window_accepts_and_flags_legacy(client, db, make_user, monkeypatch):
    monkeypatch.setenv(service.LEGACY_ENV, "1")
    u, _priv, pub = _owner(client, make_user)
    body, _k = protocol.encrypt_entry_legacy(GUESS, pub)
    out = client.post("/v1/vault/entries", json=body, headers=auth(u)).json()
    assert out["commit_alg"] == "sha256" and out["commitment_legacy"] is True
    assert protocol.verify_commitment(out["sha256"], GUESS, b"", "sha256")
    listed = client.get("/v1/vault/entries", headers=auth(u)).json()
    assert listed[0]["commitment_legacy"] is True
    # closing the window keeps the old entry readable, sealed and flagged; it only stops new ones
    monkeypatch.delenv(service.LEGACY_ENV)
    got = client.get(f"/v1/vault/entries/{out['id']}", headers=auth(u))
    assert got.status_code == 200 and got.json()["commitment_legacy"] is True and got.json()["seal_id"]
    assert client.post("/v1/vault/entries", json=body, headers=auth(u)).status_code == 422


def test_pre_migration_rows_read_as_legacy(db, make_user):
    u = make_user()
    e = service.create_entry(db, u.id, "AA==", "AA==", {"v": 1, "epk": "a" * 43 + "=", "nonce": "", "ct": ""}, "a" * 64,
                             encrypted_meta={"nonce": "AA==", "ct": "AA=="})
    db.execute(text("UPDATE vault_entries SET commit_alg = 'sha256' WHERE id = :i"), {"i": e.id})
    db.refresh(e)
    assert service.commit_info(e) == {"commit_alg": "sha256", "commitment_legacy": True}


@pytest.mark.parametrize("alg,meta", [("hmac-sha256-salted/v2", None), ("md5", {"nonce": "a", "ct": "b"})])
def test_bad_commitment_requests_rejected(client, make_user, alg, meta):
    u, _priv, pub = _owner(client, make_user)
    body, _k = protocol.encrypt_entry(GUESS, pub)
    body.update(commit_alg=alg, encrypted_meta=meta)
    assert client.post("/v1/vault/entries", json=body, headers=auth(u)).status_code == 422
