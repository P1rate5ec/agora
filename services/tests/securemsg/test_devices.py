"""Device keys: proof, approval, recovery, names, renewal and the history contacts pin."""
import time
from datetime import timedelta

from agora.core.ids import utcnow
from agora.core.models import EventLog
from agora.modules.securemsg import history, protocol
from agora.modules.securemsg.models import SecuremsgChallenge, SecuremsgDevice
from tests.conftest import auth

from .helpers import URL, PgpKey, Phone, code


def _kinds(db, user) -> list[str]:
    return [e.payload.get("kind") for e in db.query(EventLog).all() if e.type == "notify" and e.payload["user_id"] == user.id]


def test_first_device_is_active_and_described_to_its_owner_only(pair):
    a, b = pair
    mine = a.me()[0]
    assert mine["state"] == "active" and mine["fingerprint"] == a.fpr and mine["restored"] is False
    a.client.put(f"{URL}/devices/{a.id}/name", json={"name": "  Ada's\nlaptop " + "x" * 60}, headers=auth(a.user))
    assert a.me()[0]["name"] == ("Ada's laptop " + "x" * 60)[:40]
    seen = b.keys_of(a.user)
    assert set(seen["users"][a.user.id][0]) == {"device_id", "suite", "bundle", "openpgp_key", "fingerprint", "added_at"}
    assert "laptop" not in str(seen) and seen["info"][a.user.id]["display_name"] == "Ada"


def test_a_key_needs_proof_that_you_hold_it(client, make_user, pair):
    ada, _ = pair
    mallory = Phone(client, make_user("Mallory"))
    # someone else's public key with one's own signature
    r = mallory.post("/devices", {"suite": "openpgp", "openpgp_key": ada.key.public(),
                                  **mallory.prove("register", "openpgp", ada.fpr)})
    assert code(r) == "bad_proof"
    # a proof made for another account does not carry over
    thief = Phone(client, mallory.user, ada.key)
    stolen = ada.prove("register", "openpgp", ada.fpr)
    assert code(thief.try_register(**stolen)) == "bad_challenge"
    # even the holder cannot put one key on two accounts
    assert code(thief.try_register()) == "key_in_use"


def test_a_challenge_works_once_for_one_purpose_and_ends(client, make_user, db):
    u = make_user()
    phone = Phone(client, u)
    used = phone.prove("register", "openpgp", phone.fpr)
    assert phone.try_register(**used).status_code == 200
    assert code(phone.try_register(**used)) == "bad_challenge"
    assert code(phone.try_register(**phone.prove("recover", "openpgp", phone.fpr))) == "bad_challenge"
    late = phone.prove("register", "openpgp", phone.fpr)
    db.query(SecuremsgChallenge).update({"expires_at": utcnow() - timedelta(seconds=1)})
    db.commit()
    assert code(phone.try_register(**late)) == "bad_challenge"


def test_adding_a_device_needs_a_fresh_sign_in(client, make_user):
    stale = {"Authorization": f"Bearer dev:{make_user().id}::at={int(time.time()) - 3600}"}
    for purpose in ("register", "recover"):
        r = client.post(f"{URL}/devices/challenge", json={"purpose": purpose}, headers=stale)
        assert r.status_code == 401 and r.json()["detail"]["code"] == "reauth_required"
    assert client.post(f"{URL}/devices/challenge", json={"purpose": "approve"}, headers=stale).status_code == 200


def test_a_second_device_waits_for_the_first(client, pair, db):
    a, b = pair
    second = Phone(client, a.user).register()
    assert [d["state"] for d in a.me()] == ["active", "pending"]
    assert [d["device_id"] for d in b.keys_of(a.user)["users"][a.user.id]] == [a.id]  # contacts do not see it
    assert code(b.send([second])) == "unknown_device" and code(second.fetch()) == "device_pending"
    assert code(second.send([b])) == "device_pending"
    # it cannot approve itself, and a contact cannot approve it
    assert code(second.approve(second)) == "device_pending"
    r = b.post("/devices/approve", {"device_id": second.id, "approver_device_id": b.id,
                                    **b.prove("approve", b.id, b.fpr, second.id, second.fpr)})
    assert r.status_code == 404
    wrong = second.key.prove("anything")
    assert code(a.post("/devices/approve", {"device_id": second.id, "approver_device_id": a.id,
                                            **a.prove("approve", a.id, a.fpr, second.id, second.fpr), "proof": wrong})) == "bad_proof"
    r = a.approve(second)
    assert r.status_code == 200 and r.json()["state"] == "active" and r.json()["approved_by_device_id"] == a.id
    assert b.send([second]).status_code == 200 and len(second.items()) == 1
    assert "securemsg.device_approved" in _kinds(db, a.user)


def test_history_is_chained_signed_and_only_grows(client, pair):
    a, b = pair
    pinned = b.keys_of(a.user)["info"][a.user.id]
    second = Phone(client, a.user).register()
    a.approve(second)
    a.client.delete(f"{URL}/devices/{a.id}", headers=auth(a.user))
    got = b.post("/history/query", {"user_id": a.user.id}).json()["entries"]
    assert [(e["seq"], e["event"], e["fingerprint"]) for e in got] == [
        (1, "added", a.fpr), (2, "approved", second.fpr), (3, "removed", a.fpr)]
    prev = ""
    for e in got:
        assert e["prev"] == prev and e["hash"] == history.entry_hash(e)
        prev = e["hash"]
    assert pinned["history_head"] == got[0]["hash"]
    now = b.keys_of(a.user)["info"][a.user.id]
    assert (now["history_seq"], now["history_head"]) == (3, prev)
    rest = b.post("/history/query", {"user_id": a.user.id, "after_seq": 1}).json()["entries"]
    assert [e["seq"] for e in rest] == [2, 3]
    # a contact can check the approval against the key they already knew
    from datetime import UTC, datetime

    from agora.modules.securemsg.pgpkeys import check_public_key, verify_detached

    known = check_public_key(a.key.public(), datetime.now(UTC))
    ok = got[1]
    assert ok["by_fingerprint"] == a.fpr and second.fpr in ok["statement"] and a.user.id in ok["statement"]
    assert verify_detached(known, ok["signature"], ok["statement"].encode(), datetime.now(UTC))


def test_strangers_cannot_read_history(client, make_user, pair):
    eve = Phone(client, make_user()).register()
    assert eve.post("/history/query", {"user_id": pair[0].user.id}).json() == {"entries": []}


def test_recovery_waits_and_can_be_refused(client, pair, db):
    a, b = pair
    new = Phone(client, a.user).register()
    r = new.post("/devices/recover", {"device_id": new.id, **new.prove("recover", new.id, new.fpr)})
    assert r.status_code == 200 and r.json()["state"] == "pending" and r.json()["recovery_ready_at"]
    assert "securemsg.recovery" in _kinds(db, a.user)
    r = new.post("/devices/recover/finish", {"device_id": new.id})
    assert r.status_code == 409 and code(r) == "recovery_wait" and r.json()["detail"]["ready_at"]
    assert client.delete(f"{URL}/devices/{new.id}", headers=auth(a.user)).status_code == 200  # refused from the old device
    assert new.post("/devices/recover/finish", {"device_id": new.id}).status_code == 404
    assert len(b.keys_of(a.user)["users"][a.user.id]) == 1
    assert [e["event"] for e in b.post("/history/query", {"user_id": a.user.id}).json()["entries"]] == ["added"]


def test_recovery_replaces_every_other_device(client, pair, db):
    a, b = pair
    b.send([a])
    new = Phone(client, a.user).register()
    new.post("/devices/recover", {"device_id": new.id, **new.prove("recover", new.id, new.fpr)})
    db.query(SecuremsgDevice).filter_by(id=new.id).update({"recovery_ready_at": utcnow() - timedelta(seconds=1)})
    db.commit()
    assert new.post("/devices/recover/finish", {"device_id": new.id}).json()["state"] == "active"
    assert [d["device_id"] for d in b.keys_of(a.user)["users"][a.user.id]] == [new.id]
    assert [e["event"] for e in b.post("/history/query", {"user_id": a.user.id}).json()["entries"]] == [
        "added", "removed", "reset"]
    assert a.fetch().status_code == 404 and new.items() == []


def test_removing_every_device_does_not_skip_the_wait(client, pair):
    a, b = pair
    client.delete(f"{URL}/devices/{a.id}", headers=auth(a.user))
    again = Phone(client, a.user).register()
    assert again.me()[0]["state"] == "pending"
    info = b.keys_of(a.user)
    assert a.user.id in info["info"] and a.user.id not in info["users"]


def test_restore_from_a_backup_keeps_the_device_and_its_mail(client, pair):
    a, b = pair
    assert b.send([a]).status_code == 200
    restored = Phone(client, a.user, a.key)
    r = restored.try_register()
    assert r.json()["device_id"] == a.id and r.json()["restored"] is True and r.json()["state"] == "active"
    assert len(restored.items()) == 1
    client.delete(f"{URL}/devices/{a.id}", headers=auth(a.user))
    assert code(Phone(client, a.user, a.key).try_register()) == "key_removed"


def test_renewing_a_key_keeps_the_fingerprint(client, make_user, connect, pair):
    a, b = pair
    a.key.ends = 90 * 86400
    renewed = a.key.public().strip()
    r = client.put(f"{URL}/devices/{a.id}/key", json={"openpgp_key": renewed}, headers=auth(a.user))
    assert r.status_code == 200 and r.json()["fingerprint"] == a.fpr
    assert b.keys_of(a.user)["users"][a.user.id][0]["openpgp_key"] == renewed
    r = client.put(f"{URL}/devices/{a.id}/key", json={"openpgp_key": PgpKey().public()}, headers=auth(a.user))
    assert code(r) == "bad_key"


def test_device_limit_and_attempt_limit(client, make_user, monkeypatch):
    from agora.modules.securemsg import policy

    monkeypatch.setattr(policy, "MAX_DEVICES", 2)
    u = make_user()
    for _ in range(2):
        Phone(client, u).register()
    assert code(Phone(client, u).try_register()) == "too_many_devices"
    v = make_user()
    for _ in range(10):
        p = Phone(client, v).register()
        client.delete(f"{URL}/devices/{p.id}", headers=auth(v))
    r = Phone(client, v).try_register()
    assert r.status_code == 429 and code(r) == "slow_down"


def test_post_quantum_devices_follow_the_same_rules(client, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_SECUREMSG_PQ", "1")
    u = make_user()
    first, second = (Phone(client, u, protocol.Device(u.id)).register() for _ in range(2))
    assert [d["state"] for d in first.me()] == ["active", "pending"]
    bad = protocol.Device(u.id).sign(b"x")
    assert code(Phone(client, u, protocol.Device(u.id)).try_register(proof=bad)) == "bad_proof"
    assert first.approve(second).json()["state"] == "active"
    extra = {**first.key.bundle(), "note": "hello"}
    r = client.put(f"{URL}/devices/{first.id}/prekey", json={"bundle": extra}, headers=auth(u))
    assert code(r) == "bad_key"
