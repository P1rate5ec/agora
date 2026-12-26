"""Outside timestamps are really checked: a wrong, refused, replayed or forged answer never counts."""
from __future__ import annotations

import base64
import hashlib
import shutil
import subprocess
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.x509.oid import ExtendedKeyUsageOID

from agora.core import sideeffects
from agora.core.config import get_settings
from agora.modules.seal import api, ots, timestamping
from agora.modules.seal.models import Proof
from agora.modules.seal.rfc3161 import BadTimestamp, build_tsq, verify_response
from tests.seal.fakes import REFUSED, FakeCalendar, FakeTSA

H = hashlib.sha256(b"x").hexdigest()


@pytest.fixture
def outside(monkeypatch):
    tsa, cal = FakeTSA(), FakeCalendar()
    state = {"tsa": lambda body: tsa.answer(body), "calls": 0}

    def send(method, url, body, headers):
        state["calls"] += 1
        if url.startswith("https://tsa"):
            return state["tsa"](body)
        return cal.digest(body) if method == "POST" else cal.timestamp(url.rsplit("/", 1)[1])

    monkeypatch.setenv("AGORA_SEAL_TSA_URL", "https://tsa.example/tsr")
    monkeypatch.setenv("AGORA_SEAL_OTS_CALENDARS", "https://cal.example")
    timestamping.set_transport(send)
    yield tsa, cal, state
    timestamping.set_transport(None)


def _proof(db, sid, method) -> Proof:
    db.expire_all()
    return db.query(Proof).filter_by(seal_id=sid, method=method).one()


def test_sealing_never_waits_for_the_network_and_completes_after_commit(db, make_user, outside):
    _tsa, cal, state = outside
    s = api.seal_payload(db, make_user().id, b"x", "t")
    assert state["calls"] == 0 and s["timestamp"]["methods"] == {"local_chain": "complete", "rfc3161": "pending",
                                                                "opentimestamps": "pending"}
    sideeffects.drain(db)
    rfc = _proof(db, s["seal_id"], "rfc3161")
    assert rfc.status == "complete" and rfc.data["verified"]["authority"] == "CN=Test TSA"
    assert rfc.data["sandbox"] is True and rfc.data["verified"]["trusted"] is False  # a test double says so
    assert _proof(db, s["seal_id"], "opentimestamps").status == "pending"
    assert api.upgrade_pending_proofs(db) == 0
    cal.mined = True
    assert api.upgrade_pending_proofs(db) == 1
    done = _proof(db, s["seal_id"], "opentimestamps")
    assert cal.asked[-1] == cal.commitment.hex() != H  # asked for the commitment, not for our own hash
    root = hashlib.sha256(hashlib.sha256(b"abc" + cal.commitment).digest()).digest()
    assert done.data["bitcoin"]["height"] == 840000 and done.data["bitcoin"]["merkle_root"] == root[::-1].hex()
    file = base64.b64decode(done.data["ots_b64"])
    assert file.startswith(ots.HEADER + b"\x08" + bytes.fromhex(H))
    atts = ots.parse(file[len(ots.HEADER) + 33:], bytes.fromhex(H))
    assert [(a.kind, a.message) for a in atts] == [("bitcoin", root)]
    bundle = api.proof_bundle(db, s["seal_id"])
    assert bundle["sandbox"] is True and api.verify_bundle(bundle, content=b"x")["ok"]


@pytest.mark.parametrize("answer", [
    lambda tsa, q: b"\x30\x03" + q, lambda tsa, q: b"", lambda tsa, q: b"<html>error</html>", lambda tsa, q: REFUSED,
    lambda tsa, q: tsa.answer(q, digest=b"\x01" * 32), lambda tsa, q: tsa.answer(q, nonce=5),
    lambda tsa, q: tsa.answer(q, break_signature=True), lambda tsa, q: tsa.answer(q) + b"\x00",
    lambda tsa, q: tsa.answer(q, at=datetime.now(UTC) + timedelta(hours=2)),
    lambda tsa, q: tsa.answer(q, at=datetime.now(UTC) - timedelta(days=400)),
])
def test_bad_authority_answers_are_failed_not_complete(db, make_user, outside, answer):
    tsa, _cal, state = outside
    state["tsa"] = lambda q: answer(tsa, q)
    s = api.seal_payload(db, make_user().id, b"x", "t")
    sideeffects.drain(db)
    row = _proof(db, s["seal_id"], "rfc3161")
    assert row.status == "failed" and row.data["error"] and "tsr_b64" not in row.data
    state["tsa"] = lambda q: tsa.answer(q)
    assert api.upgrade_pending_proofs(db) == 1  # tried again, and right this time
    assert "error" not in _proof(db, s["seal_id"], "rfc3161").data


def test_certificate_must_be_for_timestamping_and_trust_is_reported(tmp_path, monkeypatch):
    tsa, web = FakeTSA(), FakeTSA(eku=ExtendedKeyUsageOID.SERVER_AUTH)
    q = build_tsq(H, 9)
    with pytest.raises(BadTimestamp, match="not for timestamping"):
        verify_response(web.answer(q), H, 9)
    ca = tmp_path / "ca.pem"
    ca.write_bytes(tsa.ca_pem())
    monkeypatch.setenv("AGORA_SEAL_TSA_CA_FILE", str(ca))
    assert verify_response(tsa.answer(q), H, 9)["trusted"] is True
    assert verify_response(FakeTSA().answer(q), H, 9)["trusted"] is False  # same names, another CA


@pytest.mark.skipif(shutil.which("openssl") is None or "LibreSSL" in subprocess.run(
    ["openssl", "version"], capture_output=True, text=True, check=False).stdout, reason="needs OpenSSL with `ts`")
def test_our_request_and_check_agree_with_openssl(tmp_path):
    tsa, q = FakeTSA(), build_tsq(H, 12345)
    for name, data in (("q.tsq", q), ("a.tsr", tsa.answer(q)), ("ca.pem", tsa.ca_pem())):
        (tmp_path / name).write_bytes(data)
    out = subprocess.run(["openssl", "ts", "-verify", "-queryfile", "q.tsq", "-in", "a.tsr", "-CAfile", "ca.pem"],
                         cwd=tmp_path, capture_output=True, text=True, check=False)
    assert "Verification: OK" in out.stdout + out.stderr, out.stdout + out.stderr


@pytest.mark.parametrize("bad", [b"", b"\x00", b"\x99", b"\xf0\xff\xff\xff\xff\xff\xff", b"\x08" * 400, b"\xff" * 300,
                                 b"\x00" + b"\x01" * 8 + b"\x05ab"])
def test_malformed_calendar_answers_are_refused(bad):
    with pytest.raises(ots.BadOts):
        ots.parse(bad, b"\x00" * 32)


def test_one_stuck_proof_does_not_starve_the_others(db, make_user, outside):
    _tsa, cal, _state = outside
    u = make_user()
    ids = [api.seal_payload(db, u.id, f"p{i}".encode(), "t")["seal_id"] for i in range(3)]
    db.flush()
    for _ in range(6):
        api.upgrade_pending_proofs(db, limit=1)
    assert all(_proof(db, i, "rfc3161").status == "complete" for i in ids)
    assert cal.asked


def test_sandbox_timestamp_is_labelled_and_never_in_production(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_SEAL_SANDBOX_TIMESTAMP", "1")
    s = api.seal_payload(db, make_user().id, b"x", "t")
    assert s["timestamp"]["methods"]["sandbox"] == "test"
    b = api.proof_bundle(db, s["seal_id"])
    assert b["sandbox"] and "TEST TIMESTAMP" in next(p for p in b["proofs"] if p["method"] == "sandbox")["data"]["note"]
    assert next(c for c in api.verify_bundle(b, content=b"x")["checks"] if c["name"] == "sandbox")["ok"] is False
    monkeypatch.setattr(type(get_settings()), "is_production", property(lambda self: True))
    assert [t.method for t in timestamping.configured_timestampers()] == ["local_chain"]
