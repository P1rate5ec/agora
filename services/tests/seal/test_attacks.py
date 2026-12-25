"""Forging, backdating and guessing: what somebody without Agora's key, or without the owner's yes, must never manage."""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import random

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from agora.core.config import get_settings
from agora.modules.seal import api, ots, signing, timestamping
from agora.modules.seal.models import Proof
from agora.modules.seal.timestamping import chain_entry_hash
from agora.modules.seal.verify import bitcoin_blocks, main, verify_bundle
from tests.conftest import auth

SECRET = b"room temperature, 2.1 GPa"
H = hashlib.sha256(SECRET).hexdigest()
D = bytes.fromhex(H)
ROOT = b"\x07" * 32


def _checks(r: dict) -> dict:
    return {c["name"]: c["ok"] for c in r["checks"]}


# ---- backdated proof files ------------------------------------------------------------------------------------------
def _backdated(signed: bool) -> dict:
    at, prev = "2001-01-01T00:00:00+00:00", "0" * 64
    entry = chain_entry_hash(1, prev, H, "seal_x", at)
    bundle = {"format": "agora-seal-proof/v1", "sha256": H, "sealed_at": at, "proofs": [
        {"method": "local_chain", "status": "complete",
         "data": {"seq": 1, "prev_hash": prev, "sha256": H, "seal_id": "seal_x", "at": at, "entry_hash": entry}},
        {"method": "opentimestamps", "status": "complete", "data": {"bitcoin": {"height": 1}}}]}
    if signed:
        k = Ed25519PrivateKey.generate()
        bundle["signature"] = {"public_key": k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex(),
                               "signature": k.sign(f"{signing.DOMAIN}|{entry}".encode()).hex()}
    return bundle


@pytest.mark.parametrize("signed", [False, True])
def test_a_home_made_backdated_file_is_never_agoras(client, make_user, tmp_path, signed):
    bundle = _backdated(signed)
    r = verify_bundle(bundle, content=SECRET)
    assert r["made_by_agora"] is None and _checks(r)["opentimestamps"] is False  # the word "complete" proves nothing
    assert r["ok"] is signed  # numbers fit, but nobody is told that Agora made it
    f = tmp_path / "p.json"
    f.write_text(json.dumps(bundle))
    assert main(["verify", str(f), H]) == (3 if signed else 1)
    for sha in (H, None):
        v = client.post("/v1/seal/verify-bundle", json={"bundle": bundle, "sha256": sha}, headers=auth(make_user())).json()
        assert not v["ok"] and not v["made_by_agora"] and not v["in_agora_chain"]


def test_a_real_entry_with_a_new_date_is_not_in_the_chain(client, db, make_user):
    u = make_user()
    good = api.proof_bundle(db, api.seal_payload(db, u.id, SECRET, "t")["seal_id"])
    db.commit()
    bad = copy.deepcopy(good)
    bad["proofs"][0]["data"]["at"] = bad["sealed_at"] = "2001-01-01T00:00:00+00:00"  # but the genuine entry hash
    ask = lambda b: client.post("/v1/seal/verify-bundle", json={"bundle": b, "sha256": H}, headers=auth(u)).json()
    assert ask(good)["ok"] and ask(good)["made_by_agora"] and not ask(bad)["ok"] and not ask(bad)["in_agora_chain"]
    good["signature"] = None  # found in the chain itself: still Agora's
    assert ask(good)["ok"] and ask(good)["made_by_agora"]


def test_the_public_development_key_signs_nothing_that_counts_in_production(client, make_user, monkeypatch):
    b = _backdated(False)
    b["signature"] = signing.sign_entry(b["proofs"][0]["data"]["entry_hash"])
    u = make_user()
    monkeypatch.setattr(type(get_settings()), "is_production", property(lambda self: True))
    r = client.post("/v1/seal/verify-bundle", json={"bundle": b, "sha256": H}, headers=auth(u))
    assert r.status_code == 200 and not r.json()["ok"]


# ---- an approver of a closed seal ------------------------------------------------------------------------------------
def test_an_approver_learns_the_value_only_when_it_opens(client, db, make_user, monkeypatch):
    from agora.modules.seal import member

    monkeypatch.setattr(member, "_reachable_pair", lambda db, a, b: True)
    o, a = make_user(), make_user()
    s = client.post("/v1/seal/hash", headers=auth(o), json={
        "sha256": H, "title": "Plan", "release_policy": {"type": "all_of", "approvers": [a.id]}}).json()
    link = s["timestamp"]["chain_entry_hash"]
    sid = s["seal_id"]
    for r in (client.get(f"/v1/seal/{sid}", headers=auth(a)), client.get("/v1/seal/shared", headers=auth(a))):
        assert r.status_code == 200 and H not in r.text and link not in r.text
    assert client.post(f"/v1/seal/{sid}/verify", json={"sha256": H}, headers=auth(a)).status_code == 403
    r = client.get(f"/v1/seal/{sid}/proof", headers=auth(a))
    assert r.status_code == 403 and H not in r.text
    assert client.post(f"/v1/seal/{sid}/verify", json={"sha256": H}, headers=auth(o)).json()["matches"]
    assert client.post(f"/v1/seal/{sid}/approve", headers=auth(a)).json()["sha256"] == H
    assert client.get(f"/v1/seal/{sid}/proof", headers=auth(a)).headers["cache-control"] == "no-store"


# ---- OpenTimestamps, byte by byte ------------------------------------------------------------------------------------
def _att(tag: bytes, payload: bytes) -> bytes:
    return b"\x00" + tag + ots.varint(len(payload)) + payload


def _pending(uri: bytes) -> bytes:
    return _att(ots.PENDING, ots.varint(len(uri)) + uri)


BLOCK = _att(ots.BITCOIN, ots.varint(840000))


@pytest.mark.parametrize("bad", [
    _att(ots.BITCOIN, ots.varint(840000) + b"\x00"), _att(ots.BITCOIN, b""), _att(ots.PENDING, b"\x01a\x00"),
    b"\xf0\x00" + BLOCK, b"\xf1\x00" + BLOCK, BLOCK + b"\x00", b"\xff" + BLOCK, b"\xf0\x01a" + BLOCK, BLOCK[:-1],
    b"\x67" + BLOCK,
])
def test_only_the_official_form_counts(bad):
    with pytest.raises(ots.BadOts):
        ots.parse(bad, D)
    with pytest.raises(ValueError):
        if not bitcoin_blocks(ots.HEADER + b"\x08" + D + bad, D):
            raise ValueError("no block")


def test_the_two_readers_agree_on_forks_and_never_crash_on_noise():
    fork = b"\xf0\x03abc\x08" + b"\xff" + b"\xf1\x02zz\x08" + BLOCK + b"\xff" + _pending(b"https://a.example") + b"\x08" + BLOCK
    a = hashlib.sha256(D + b"abc").digest()
    roots = [hashlib.sha256(b"zz" + a).digest(), hashlib.sha256(a).digest()]
    found = ots.parse(fork, D)
    assert [x.kind for x in found] == ["bitcoin", "pending", "bitcoin"] and [x.message for x in found if x.kind == "bitcoin"] == roots
    assert bitcoin_blocks(ots.HEADER + b"\x08" + D + fork, D) == [(840000, r[::-1].hex()) for r in roots]
    for x in found:  # each path alone is a complete proof
        if x.kind == "bitcoin":
            assert len(bitcoin_blocks(ots.ots_file(D, x.path, x.raw), D)) == 1
    rnd = random.Random(7)
    for _ in range(3000):
        noise = bytearray(fork)
        for _ in range(rnd.randint(1, 4)):
            noise[rnd.randrange(len(noise))] = rnd.randrange(256)
        try:
            mine = [(x.height, ots.block_root(x.message)) for x in ots.parse(bytes(noise), D) if x.kind == "bitcoin"]
        except ots.BadOts:
            continue
        assert bitcoin_blocks(ots.HEADER + b"\x08" + D + bytes(noise), D) == mine


@pytest.fixture
def calendar(monkeypatch):
    calls: list[tuple[str, str, bytes | None]] = []
    state: dict = {"uri": b"https://bob.btc.calendar.opentimestamps.org", "final": BLOCK}

    def send(method, url, body, headers):
        calls.append((method, url, body))
        if method == "POST":
            return b"\xf0\x04salt\x08" + _pending(state["uri"])
        return state["final"]

    monkeypatch.setenv("AGORA_SEAL_OTS_CALENDARS", "https://pool.example")
    timestamping.set_transport(send)
    yield state, calls
    timestamping.set_transport(None)


def _stamp(db, user) -> Proof:
    sid = api.seal_payload(db, user.id, SECRET, "t")["seal_id"]
    api.upgrade_pending_proofs(db)
    return db.query(Proof).filter_by(seal_id=sid, method="opentimestamps").one()


def test_the_calendar_never_sees_the_value_and_the_file_still_starts_from_it(db, make_user, calendar):
    _state, calls = calendar
    p = _stamp(db, make_user())
    assert p.status == "complete"
    sent = calls[0][2]
    assert sent != D and sent == hashlib.sha256(D + bytes.fromhex(p.data["nonce"])).digest()
    commitment = hashlib.sha256(sent + b"salt").digest()
    assert calls[1][1] == f"https://bob.btc.calendar.opentimestamps.org/timestamp/{commitment.hex()}"
    assert bitcoin_blocks(base64.b64decode(p.data["ots_b64"]), D) == [(840000, commitment[::-1].hex())]
    r = verify_bundle(api.proof_bundle(db, p.seal_id), content=SECRET)
    assert _checks(r)["opentimestamps"] and "840000" in r["checks"][-1]["detail"]


@pytest.mark.parametrize("uri", [b"http://169.254.169.254", b"https://evil.example", b"file:///etc/passwd",
                                 b"https://calendar.opentimestamps.org.evil.example", b"http://a.calendar.opentimestamps.org",
                                 b"https://evil.example/a.calendar.opentimestamps.org"])
def test_a_calendar_cannot_send_the_server_elsewhere(db, make_user, calendar, uri):
    state, calls = calendar
    state["uri"] = uri
    _stamp(db, make_user())
    assert all(u.startswith("https://pool.example/") for _, u, _ in calls)


@pytest.mark.parametrize("final", [_pending(b"https://pool.example"), b"\xf0\x00" + BLOCK, _att(b"\x01" * 8, b"\x01"),
                                   _att(ots.BITCOIN, b"\x01\x01"), b"\xf0\x01a" + BLOCK, b"Pending confirmation in Bitcoin"])
def test_nothing_short_of_a_bitcoin_attestation_is_complete(db, make_user, calendar, final):
    calendar[0]["final"] = final
    p = _stamp(db, make_user())
    assert p.status == "pending" and "ots_b64" not in p.data
    assert _checks(verify_bundle(api.proof_bundle(db, p.seal_id), content=SECRET))["opentimestamps"] is False


def test_a_proof_from_before_the_random_bytes_still_completes(db, calendar):
    status, data = timestamping.OpenTimestampsTimestamper(["https://pool.example"]).upgrade(
        {"digest": H, "calendars": ["https://pool.example"], "calendar_responses_b64": {}})
    assert status == "complete" and bitcoin_blocks(base64.b64decode(data["ots_b64"]), D)


def test_a_valid_block_proof_of_another_hash_is_refused():
    other = ots.ots_file(b"\x05" * 32, b"", BLOCK)
    b = _backdated(True)
    b["proofs"][1]["data"] = {"ots_b64": base64.b64encode(other).decode()}
    assert _checks(verify_bundle(b, content=SECRET))["opentimestamps"] is False
