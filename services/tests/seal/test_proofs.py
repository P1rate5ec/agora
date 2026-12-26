"""The proof file: self-contained, signed, blinded on request, and safe to feed garbage to the checker."""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import secrets
import subprocess
import sys

import pytest

from agora.modules.seal import api, crypto, service, signing
from agora.modules.seal.models import ChainEntry, Seal
from agora.modules.seal.verify import main, verify_bundle
from tests.conftest import auth

H = hashlib.sha256(b"yes").hexdigest()


def _names(r):
    return {c["name"]: c["ok"] for c in r["checks"]}


def test_signed_proof_checks_offline_with_a_separate_process(db, make_user, tmp_path):
    s = api.seal_payload(db, make_user().id, b"data", "t")
    bundle = api.proof_bundle(db, s["seal_id"])
    key = signing.public_keys()[0]
    assert bundle["signature"]["public_key"] == key["public_key"] and key["test_key"] is True
    f, c = tmp_path / "proof.json", tmp_path / "file.bin"
    f.write_text(json.dumps(bundle))
    c.write_bytes(b"data")
    script = service.__file__.replace("service.py", "verify.py")
    ok = subprocess.run([sys.executable, "-I", script, str(f), str(c), key["public_key"]], capture_output=True, text=True, check=False)
    assert ok.returncode == 0 and json.loads(ok.stdout)["ok"]
    assert main(["verify", str(f), hashlib.sha256(b"other").hexdigest()]) == 1
    assert main(["verify"]) == 2


def test_a_self_made_chain_entry_is_not_accepted_as_agoras(db, make_user):
    """Anyone can compute a consistent entry with an old date; only Agora's key can sign it."""
    s = api.seal_payload(db, make_user().id, b"data", "t")
    keys = [k["public_key"] for k in signing.public_keys()]
    forged = copy.deepcopy(api.proof_bundle(db, s["seal_id"]))
    d = forged["proofs"][0]["data"]
    d["at"] = "2001-01-01T00:00:00+00:00"
    from agora.modules.seal.timestamping import chain_entry_hash

    d["entry_hash"] = chain_entry_hash(d["seq"], d["prev_hash"], d["sha256"], d["seal_id"], d["at"])
    r = verify_bundle(forged, content=b"data", public_keys=keys)
    assert _names(r)["local_chain"] is True and _names(r)["signature"] is False and not r["ok"]
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    mine = Ed25519PrivateKey.generate()
    forged["signature"] = {"public_key": mine.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex(),
                           "signature": mine.sign(f"agora-seal-signature/v1|{d['entry_hash']}".encode()).hex()}
    assert not verify_bundle(forged, content=b"data", public_keys=keys)["ok"]


def test_blinded_seal_cannot_be_guessed_but_can_be_proven(client, db, make_user):
    o, x = make_user(), make_user()
    salt = secrets.token_hex(32)
    value = service.salted_commitment(H, salt)
    r = client.post("/v1/seal/hash", headers=auth(o), json={"sha256": value, "commit_alg": "hmac-sha256-salted/v1",
                                                            "salt": salt, "title": "Answer", "kind": "idea"})
    assert r.status_code == 200, r.text
    sid = r.json()["seal_id"]
    assert r.json()["code_kept"] and salt not in r.text
    row = db.get(Seal, sid)
    assert row.sha256 == value and salt not in (row.salt_sealed or "")
    # the plain hash of a guess matches nothing public
    assert db.query(ChainEntry).filter_by(sha256=H).count() == 0
    proof = client.get(f"/v1/seal/{sid}/proof", headers=auth(o)).json()
    assert proof["blinding"]["salt"] == salt
    assert verify_bundle(proof, content=b"yes")["ok"] and not verify_bundle(proof, content=b"no")["ok"]
    assert client.post(f"/v1/seal/{sid}/verify", json={"sha256": H}, headers=auth(o)).json()["matches"]
    without = {**proof, "blinding": {**proof["blinding"], "salt": None}}
    r = verify_bundle(without, content=b"yes")
    assert not r["ok"] and "secret code" in r["checks"][0]["detail"]
    v = client.post("/v1/seal/verify-bundle", json={"bundle": proof, "sha256": H}, headers=auth(x)).json()
    assert v["ok"] and v["in_agora_chain"]


def test_code_can_stay_on_the_device(client, make_user):
    o = make_user()
    value = service.salted_commitment(H, "ab" * 32)
    s = client.post("/v1/seal/hash", headers=auth(o), json={"sha256": value, "commit_alg": "hmac-sha256-salted/v1"}).json()
    assert s["code_kept"] is False
    assert client.get(f"/v1/seal/{s['seal_id']}/proof", headers=auth(o)).json()["blinding"]["salt"] is None
    for body in ({"sha256": value, "salt": "ab" * 32}, {"sha256": value, "commit_alg": "md5"},
                 {"sha256": value, "commit_alg": "hmac-sha256-salted/v1", "salt": "z" * 64}, {"sha256": "z" * 64}):
        assert client.post("/v1/seal/hash", headers=auth(o), json=body).status_code == 422


@pytest.mark.parametrize("bundle", [
    {}, {"proofs": "x"}, {"proofs": [1, None, {"method": "local_chain", "data": "x"}]}, {"sha256": 5, "blinding": []},
    {"sha256": "zz", "proofs": [{"method": "rfc3161", "data": {"tsr_b64": "***"}}]},
    {"sha256": "ab" * 32, "proofs": [{"method": "local_chain", "data": {"seq": {"a": 1}, "at": None}}], "signature": {"public_key": 1}},
    {"signature": {"public_key": "00" * 32, "signature": "ff" * 64}},
    {"sha256": "ab" * 32, "blinding": {"commit_alg": "hmac-sha256-salted/v1", "salt": "é"}},
])
def test_garbage_never_crashes_the_checker(client, make_user, bundle):
    assert verify_bundle(bundle, sha256_hex="ab" * 32)["ok"] is False
    r = client.post("/v1/seal/verify-bundle", json={"bundle": bundle, "sha256": "ab" * 32}, headers=auth(make_user()))
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["in_agora_chain"] is False


def test_tampering_with_a_seal_row_or_the_end_of_the_chain_is_found(client, db, make_user):
    u = make_user()
    ids = [api.seal_payload(db, u.id, f"p{i}".encode(), "t")["seal_id"] for i in range(3)]
    db.commit()
    assert client.get("/v1/seal/chain", headers=auth(u)).json()["length"] == 3
    assert client.get("/v1/seal/chain/verify", headers=auth(u)).status_code == 403
    assert client.get("/v1/seal/chain/verify", headers=auth(u, "admin")).json()["ok"] is True
    row = db.get(Seal, ids[1])
    good, row.sha256 = row.sha256, "0" * 64
    db.flush()
    r = api.verify_chain(db)
    assert not r["ok"] and r["mismatched_seals"] == 1
    assert api.proof_bundle(db, ids[1])["signature"] is None  # a changed row is never signed
    row.sha256 = good
    db.delete(db.get(ChainEntry, 3))
    db.flush()
    r = api.verify_chain(db)
    assert not r["ok"] and r["length"] == 2 and r["mismatched_seals"] == 1


# ---- the server key -------------------------------------------------------------------------------------------------
def _key() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode()


def test_key_rotation_keeps_old_content_and_old_signatures_readable(db, make_user, monkeypatch):
    u, old = make_user(), _key()
    monkeypatch.setenv("AGORA_SEAL_SERVER_KEY", old)
    s = api.seal_payload(db, u.id, b"kept", "t", store_ciphertext=True)
    before = api.proof_bundle(db, s["seal_id"])
    monkeypatch.setenv("AGORA_SEAL_SERVER_KEY", _key())
    monkeypatch.setenv("AGORA_SEAL_SERVER_KEY_VERSION", "v2")
    with pytest.raises(crypto.KeyUnavailable):
        api.owner_payload(db, s["seal_id"], u.id)
    monkeypatch.setenv("AGORA_SEAL_SERVER_KEYS_OLD", f"v1={old}")
    assert api.owner_payload(db, s["seal_id"], u.id) == b"kept"
    assert verify_bundle(before, content=b"kept", public_keys=[k["public_key"] for k in signing.public_keys()])["ok"]
    assert api.rewrap_keys(db) == 1 and db.get(Seal, s["seal_id"]).key_version == "v2"
    monkeypatch.delenv("AGORA_SEAL_SERVER_KEYS_OLD")
    assert api.owner_payload(db, s["seal_id"], u.id) == b"kept" and api.rewrap_keys(db) == 0


def test_production_refuses_to_store_under_the_development_key(client, make_user, monkeypatch):
    from agora.core.config import get_settings

    monkeypatch.setattr(type(get_settings()), "is_production", property(lambda self: True))
    monkeypatch.delenv("AGORA_SEAL_SERVER_KEY", raising=False)
    r = client.post("/v1/seal/payload", headers=auth(make_user()), json={"payload_b64": "aGk="})
    if r.status_code == 401:
        pytest.skip("dev sign-in is off in production mode")
    assert r.status_code == 503 and "KEY" not in r.text


def test_wrong_key_gives_a_plain_answer_not_a_crash(client, db, make_user, monkeypatch):
    u = make_user()
    monkeypatch.setenv("AGORA_SEAL_SERVER_KEY", _key())
    sid = client.post("/v1/seal/payload", headers=auth(u), json={"payload_b64": "aGk="}).json()["seal_id"]
    monkeypatch.setenv("AGORA_SEAL_SERVER_KEY", _key())
    for path in ("payload", "proof"):
        r = client.get(f"/v1/seal/{sid}/{path}", headers=auth(u))
        assert r.status_code == 409 and "right now" in r.text
