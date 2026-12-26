import pytest

from agora.modules.securemsg import protocol as p
from agora.modules.securemsg import service
from agora.modules.securemsg.models import SecuremsgDelivery, SecuremsgMessage
from tests.conftest import auth

from .helpers import Phone, armor, code, pgp_message


@pytest.fixture(autouse=True)
def pq_on(monkeypatch):
    """Most tests exercise the post-quantum suite, which is off by default (AGORA_SECUREMSG_PQ)."""
    monkeypatch.setenv("AGORA_SECUREMSG_PQ", "1")


def _register(client, user, dev: p.Device) -> None:
    Phone(client, user, dev).register()


def _send(client, user, dev: p.Device, out: dict, **over):
    return client.post("/v1/securemsg/messages", json={**out, "sender_device_id": dev.device_id, **over}, headers=auth(user))


def _setup(client, make_user, connected):
    alice, bob = make_user(), make_user()
    connected.add(frozenset((alice.id, bob.id)))
    da, db_ = p.Device(alice.id), p.Device(bob.id)
    _register(client, alice, da)
    _register(client, bob, db_)
    return alice, bob, da, db_


def _bundles(client, viewer, uid) -> dict[str, dict]:
    r = client.post("/v1/securemsg/bundles/query", json={"user_ids": [uid]}, headers=auth(viewer))
    return {d["device_id"]: d["bundle"] for d in r.json()["users"].get(uid, [])}


def test_end_to_end_server_never_sees_plaintext(client, make_user, connected, db):
    alice, bob, da, dbob = _setup(client, make_user, connected)
    out = p.encrypt_message(da, "conv-abcdefgh", "draft theorem 4", _bundles(client, alice, bob.id), sent=1)
    r = _send(client, alice, da, out)
    assert r.status_code == 200, r.text
    for row in db.query(SecuremsgMessage).all():
        assert "theorem" not in row.ciphertext and "theorem" not in str(row.header)
    items = client.post("/v1/securemsg/inbox/fetch", json={"device_id": dbob.device_id}, headers=auth(bob)).json()["items"]
    assert len(items) == 1 and items[0]["sender_user_id"] == alice.id
    inner = p.decrypt_message(dbob, items[0], _bundles(client, bob, alice.id))
    assert inner["body"] == "draft theorem 4"
    r = client.post("/v1/securemsg/inbox/ack", json={"device_id": dbob.device_id,
                                                      "delivery_ids": [items[0]["delivery_id"]]}, headers=auth(bob))
    assert r.json()["deleted"] == 1
    assert db.query(SecuremsgMessage).count() == 0 and db.query(SecuremsgDelivery).count() == 0


def test_strangers_get_nothing(client, make_user, connected):
    alice, _bob, da, _ = _setup(client, make_user, connected)
    eve = make_user()
    de = p.Device(eve.id)
    _register(client, eve, de)
    assert _bundles(client, eve, alice.id) == {}
    out = p.encrypt_message(de, "conv-abcdefgh", "hi", {da.device_id: da.bundle()}, sent=1)
    r = _send(client, eve, de, out)
    assert r.status_code == 422 and "unknown recipient device" in r.text
    r = client.post("/v1/securemsg/inbox/fetch", json={"device_id": da.device_id}, headers=auth(eve))
    assert r.status_code == 404


def test_blocked_users_cannot_message(client, make_user, connected, monkeypatch):
    alice, bob, _da, _dbob = _setup(client, make_user, connected)
    from agora.modules.moderation import api as moderation_api

    monkeypatch.setattr(moderation_api, "is_blocked", lambda db, a, b: True)
    assert _bundles(client, alice, bob.id) == {}


def test_agents_refused(client, make_user):
    agent = make_user(is_agent=True)
    r = client.post("/v1/securemsg/devices", json={"suite": p.SUITE, "bundle": p.Device(agent.id).bundle(),
                                                   "challenge_id": "x", "proof": "x"}, headers=auth(agent))
    assert r.status_code == 403
    assert client.post("/v1/securemsg/devices/challenge", json={"purpose": "register"}, headers=auth(agent)).status_code == 403


def test_bad_bundles_and_private_pgp_keys_rejected(client, make_user):
    u = make_user()
    phone = Phone(client, u, p.Device(u.id))
    bundle = phone.key.bundle()
    bundle["prekey"]["id"] = "changed"
    assert code(phone.try_register(bundle=bundle)) == "bad_key"
    priv = "-----BEGIN PGP PRIVATE KEY BLOCK-----\nx\n-----END PGP PRIVATE KEY BLOCK-----"
    r = Phone(client, u).try_register(openpgp_key=priv)
    assert r.status_code == 422 and "PRIVATE" in r.text and code(r) == "private_key"
    # the same, relabelled as public
    pgp = Phone(client, u)
    relabelled = armor("PUBLIC KEY BLOCK", b"\xc5" + pgp.key.packets()[1:])
    assert code(pgp.try_register(openpgp_key=relabelled)) == "private_key"


def test_new_device_alerts_owner(client, make_user, db):
    from agora.core.models import EventLog

    u = make_user()
    _register(client, u, p.Device(u.id))
    kinds = [e.payload.get("kind") for e in db.query(EventLog).all() if e.type == "notify"]
    assert "securemsg.new_device" in kinds


def test_prekey_rotation_keeps_identity(client, make_user, connected):
    _alice, bob, _da, dbob = _setup(client, make_user, connected)
    dbob.rotate_prekey()
    r = client.put(f"/v1/securemsg/devices/{dbob.device_id}/prekey", json={"bundle": dbob.bundle()}, headers=auth(bob))
    assert r.status_code == 200
    stranger = p.Device(bob.id)
    r = client.put(f"/v1/securemsg/devices/{dbob.device_id}/prekey", json={"bundle": stranger.bundle()},
                   headers=auth(bob))
    assert r.status_code == 422


def test_revoke_drops_pending_and_device(client, make_user, connected, db):
    alice, bob, da, dbob = _setup(client, make_user, connected)
    out = p.encrypt_message(da, "conv-abcdefgh", "x", _bundles(client, alice, bob.id), sent=1)
    _send(client, alice, da, out)
    assert client.delete(f"/v1/securemsg/devices/{dbob.device_id}", headers=auth(bob)).status_code == 200
    assert db.query(SecuremsgDelivery).count() == 0
    assert _bundles(client, alice, bob.id) == {}


def test_openpgp_mode_passthrough(pair):
    alice, bob = pair
    body = alice.body([bob])
    assert alice.post("/messages", body).status_code == 200
    items = bob.items()
    assert items[0]["ciphertext"] == body["ciphertext"] and items[0]["wrapped_key"] is None
    for bad in ("plain text pretending", "-----BEGIN PGP MESSAGE-----\nhello plaintext",
                "-----BEGIN PGP MESSAGE-----\n\nx\n-----END PGP MESSAGE-----",
                pgp_message().replace("\n\n", "\nComment: from Ada\n\n", 1)):
        assert code(alice.send([bob], ciphertext=bad)) == "bad_message"


def test_header_cannot_carry_extra_metadata(client, make_user, connected):
    alice, bob, da, _dbob = _setup(client, make_user, connected)
    out = p.encrypt_message(da, "conv-abcdefgh", "x", _bundles(client, alice, bob.id), sent=1)
    out["header"]["subject"] = "leak"
    assert _send(client, alice, da, out).status_code == 422


def test_purge_expired(db, make_user):
    from datetime import timedelta

    from agora.core.ids import utcnow

    m = SecuremsgMessage(conv_id="c" * 10, msg_id="m1", sender_user_id="u", sender_device_id="s", mode=p.SUITE, header={}, ciphertext="x",
                         expires_at=utcnow() - timedelta(seconds=1))
    db.add(m)
    db.flush()
    db.add(SecuremsgDelivery(message_id=m.id, recipient_user_id="v", recipient_device_id="d",
                             expires_at=m.expires_at))
    db.flush()
    assert service.purge_expired(db) == 1
    assert db.query(SecuremsgMessage).count() == 0


def test_pq_suite_off_by_default_and_openpgp_live(client, make_user, monkeypatch):
    monkeypatch.delenv("AGORA_SECUREMSG_PQ", raising=False)
    u = make_user()
    r = Phone(client, u, p.Device(u.id)).try_register()
    assert r.status_code == 422 and "not enabled" in r.text
    assert Phone(client, u).try_register().status_code == 200


def test_config_reports_enabled_suites(client, make_user, monkeypatch):
    user = make_user()
    on = client.get("/v1/securemsg/config", headers=auth(user)).json()
    assert on["pq_enabled"] is True and p.SUITE in on["suites"] and on["default_suite"] == "openpgp"
    monkeypatch.delenv("AGORA_SECUREMSG_PQ")
    off = client.get("/v1/securemsg/config", headers=auth(user)).json()
    assert off == {**off, "pq_enabled": False, "suites": ["openpgp"], "retention_days": 14}


def test_config_refuses_agents(client, make_user):
    bot = make_user(is_agent=True)
    assert client.get("/v1/securemsg/config", headers=auth(bot)).status_code == 403


def test_inbox_items_carry_expiry(client, make_user, connected):
    alice, bob, da, dbob = _setup(client, make_user, connected)
    out = p.encrypt_message(da, "conv-abcdefgh", "short-lived", _bundles(client, alice, bob.id), sent=1)
    r = _send(client, alice, da, out, expires_in_seconds=3600)
    items = client.post("/v1/securemsg/inbox/fetch", json={"device_id": dbob.device_id}, headers=auth(bob)).json()["items"]
    assert items[0]["expires_at"][:16] == r.json()["expires_at"][:16]
