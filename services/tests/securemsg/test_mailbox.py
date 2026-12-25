"""Sending and picking up: who may, limits, paging, retries, and what happens on ban, block, removal and deletion."""
from datetime import timedelta

import pytest

from agora.core import events
from agora.core.ids import utcnow
from agora.core.models import EventLog, User
from agora.modules.securemsg import api, mailbox, policy, protocol, service
from agora.modules.securemsg.models import (
    SecuremsgChallenge,
    SecuremsgDelivery,
    SecuremsgDevice,
    SecuremsgGroup,
    SecuremsgGroupMember,
    SecuremsgKeyEvent,
    SecuremsgKeyOwner,
    SecuremsgMessage,
)
from tests.conftest import auth

from .helpers import URL, Phone, code, pgp_message

TABLES = (SecuremsgDevice, SecuremsgMessage, SecuremsgDelivery, SecuremsgKeyEvent, SecuremsgKeyOwner, SecuremsgChallenge,
          SecuremsgGroup, SecuremsgGroupMember)


def _count(db, model) -> int:
    db.expire_all()
    return db.query(model).count()


def _status(db, user, status: str) -> None:
    db.query(User).filter_by(id=user.id).update({"status": status})
    db.commit()


@pytest.mark.parametrize("status", ["banned", "deactivated", "pending", "deleted"])
def test_unreachable_accounts_get_and_give_nothing(pair, db, status):
    a, b = pair
    assert a.send([b]).status_code == 200
    _status(db, a.user, status)
    assert b.items() == []
    assert b.keys_of(a.user) == {"users": {}, "info": {}} and code(b.send([a])) == "unknown_device"
    assert b.post("/history/query", {"user_id": a.user.id}).json() == {"entries": []}
    _status(db, a.user, "active")
    assert len(b.items()) == 1  # held back, not destroyed, while the account was away


def test_a_ban_deletes_what_the_member_sent(pair, db):
    a, b = pair
    a.send([b])
    b.send([a])
    _status(db, a.user, "banned")
    events.publish(db, "user.banned", {"user_id": a.user.id, "by": "staff"})
    db.commit()
    assert [m.sender_user_id for m in db.query(SecuremsgMessage).all()] == [b.user.id]
    assert _count(db, SecuremsgDelivery) == 1


def test_a_block_deletes_waiting_mail_both_ways(client, pair, db):
    a, b = pair
    a.send([b])
    b.send([a])
    client.post(f"/v1/moderation/blocks/{a.user.id}", headers=auth(b.user))
    assert _count(db, SecuremsgMessage) == _count(db, SecuremsgDelivery) == 0


def test_a_block_made_while_the_feature_was_off_is_applied_at_pick_up(client, pair, db, monkeypatch):
    a, b = pair
    a.send([b])
    monkeypatch.setattr(events, "_handlers", {**events._handlers, "moderation.blocked": []})
    client.post(f"/v1/moderation/blocks/{a.user.id}", headers=auth(b.user))
    assert _count(db, SecuremsgMessage) == 1
    assert b.items() == [] and _count(db, SecuremsgMessage) == 0


def test_ending_a_connection_does_not_destroy_mail_already_sent(pair, connected):
    a, b = pair
    a.send([b])
    connected.clear()
    assert len(b.items()) == 1 and code(a.send([b])) == "unknown_device"


def test_mail_stays_readable_after_the_sender_removes_the_device(client, pair, db):
    a, b = pair
    a.send([b])
    client.delete(f"{URL}/devices/{a.id}", headers=auth(a.user))
    db.query(SecuremsgDevice).filter_by(id=a.id).update({"revoked_at": utcnow() - timedelta(days=40)})
    db.commit()
    service.purge_expired(db)
    db.commit()
    s = b.items()[0]["sender_device"]
    assert s["device_id"] == a.id and s["fingerprint"] == a.fpr and s["openpgp_key"] and s["revoked_at"]
    b.post("/inbox/ack", {"device_id": b.id, "delivery_ids": [i["delivery_id"] for i in b.items()]})
    service.purge_expired(db)
    db.commit()
    assert db.get(SecuremsgDevice, a.id) is None  # the key goes once nothing needs it


def test_removing_the_recipient_device_leaves_no_ciphertext(client, pair, db):
    a, b = pair
    a.send([b])
    client.delete(f"{URL}/devices/{b.id}", headers=auth(b.user))
    assert _count(db, SecuremsgDelivery) == _count(db, SecuremsgMessage) == 0


def test_a_message_goes_with_its_last_copy(client, pair, db):
    a, b = pair
    a2 = Phone(client, a.user).register()
    a.approve(a2)
    a.send([b, a2])
    for phone, left in ((b, 1), (a2, 0)):
        phone.post("/inbox/ack", {"device_id": phone.id, "delivery_ids": [phone.items()[0]["delivery_id"]]})
        assert _count(db, SecuremsgMessage) == left


def test_you_cannot_ack_or_fetch_for_someone_else(pair):
    a, b = pair
    a.send([b])
    did = b.items()[0]["delivery_id"]
    assert a.post("/inbox/ack", {"device_id": a.id, "delivery_ids": [did]}).json() == {"deleted": 0}
    assert a.post("/inbox/ack", {"device_id": b.id, "delivery_ids": [did]}).status_code == 404
    assert len(b.items()) == 1


def test_sending_needs_your_own_active_device(pair):
    a, b = pair
    assert code(a.send([b], sender_device_id=b.id)) == "unknown_device"
    assert code(a.send([a])) == "unknown_device"  # the sending device is not a recipient
    r = a.send([b, b])
    assert code(r) == "unknown_device" and r.json()["detail"]["device_ids"] == [b.id]


def test_a_retry_is_safe_and_an_id_is_used_once(pair, db):
    a, b = pair
    body = a.body([b], msg="A" * 22)
    first, again = a.post("/messages", body).json(), a.post("/messages", body).json()
    assert first["duplicate"] is False and again["duplicate"] is True and first["id"] == again["id"]
    assert _count(db, SecuremsgDelivery) == 1
    r = a.post("/messages", {**body, "ciphertext": pgp_message()})
    assert r.status_code == 409 and code(r) == "message_id_used"
    assert b.send([a], msg="A" * 22).status_code == 200  # another member's ids are their own


@pytest.mark.parametrize("bad", [
    {"v": 1}, {"v": True}, {"v": {"leak": "x"}}, {"v": "2"}, {"msg": "Z" * 200}, {"msg": 5}, {"msg": "a b c d e f"},
    {"conv": "short"}, {"conv": "x" * 65}, {"conv": ["conv-abcdefgh"]}, {"suite": protocol.SUITE}, {"subject": "hi"}])
def test_header_is_strict(pair, bad):
    a, b = pair
    body = a.body([b])
    body["header"].update(bad)
    assert code(a.post("/messages", body)) == "bad_message"


def test_unknown_fields_are_refused(pair):
    a, b = pair
    assert a.post("/messages", {**a.body([b]), "subject": "leak"}).status_code == 422
    assert code(a.send([b], nonce="AAAA")) == "bad_message"
    assert code(a.send([b], deliveries=[{"device_id": b.id, "wrapped_key": {"x": "leak"}}])) == "bad_message"


def test_pages_by_count_and_bytes_and_walks_past_kept_items(pair, monkeypatch):
    a, b = pair
    ids = [a.send([b], msg=f"message-{i:04d}").status_code and f"message-{i:04d}" for i in range(7)]
    seen, after = [], None
    while True:
        r = b.fetch(limit=3, after=after).json()
        seen.append([i["header"]["msg"] for i in r["items"]])
        after = r["next"]
        if after is None:
            break
    assert seen == [ids[:3], ids[3:6], ids[6:]]
    monkeypatch.setattr(policy, "PAGE_BYTES", 10)
    r = b.fetch().json()
    assert len(r["items"]) == 1 and r["next"]  # always at least one, however large
    assert code(b.fetch(after="nonsense")) == "bad_message"
    assert b.fetch(limit=1000).status_code == 422


def test_one_sender_cannot_fill_a_mailbox(client, make_user, connect, pair, monkeypatch):
    a, b = pair
    cleo = Phone(client, make_user("Cleo")).register()
    connect(b.user, cleo.user)
    monkeypatch.setattr(policy, "SENDER_ITEMS", 2)
    assert [a.send([b]).status_code for _ in range(2)] == [200, 200]
    r = a.send([b])
    assert r.status_code == 409 and code(r) == "mailbox_full"
    assert cleo.send([b]).status_code == 200
    monkeypatch.setattr(policy, "SENDER_ITEMS", 100)
    monkeypatch.setattr(policy, "SENDER_BYTES", 1500)
    assert code(a.send([b])) == "mailbox_full"
    monkeypatch.setattr(policy, "SENDER_BYTES", 10**9)
    monkeypatch.setattr(policy, "DEVICE_ITEMS", 3)
    assert code(cleo.send([b])) == "mailbox_full"


def test_one_full_mailbox_does_not_stop_a_group(client, make_user, connect, pair, monkeypatch):
    a, b = pair
    c = Phone(client, make_user("Cleo")).register()
    connect(a.user, c.user)
    conv = a.post("/groups", {"user_ids": [b.user.id, c.user.id]}).json()["conv"]
    for p in (b, c):
        p.post("/groups/accept", {"conv": conv})
    a.send([b], conv)
    monkeypatch.setattr(policy, "SENDER_ITEMS", 1)
    r = a.send([b, c], conv)
    assert r.status_code == 200 and r.json()["skipped"] == [{"device_id": b.id, "reason": "mailbox_full"}]
    assert len(c.items()) == 1


def test_large_message_limits(pair):
    a, b = pair
    assert a.send([b], ciphertext=pgp_message(1, 262144 + 5000)).status_code == 200  # the largest bucket fits
    assert a.send([b], ciphertext=pgp_message(1, 400_000)).status_code == 422


def test_notifications_say_nothing_and_are_not_repeated(client, pair, db):
    a, b = pair
    seen: list[dict] = []
    events.subscribe("notify")(handler := lambda _db, p: seen.append(p))
    try:
        a.send([b])
        a.send([b])
    finally:
        events._handlers["notify"].remove(handler)
    assert [(p["user_id"], p["kind"], p["title"], p["body"], p["data"]) for p in seen] == [
        (b.user.id, "securemsg.new", "New secure message", "", {})]


def test_a_muted_sender_is_delivered_quietly(client, pair, db):
    a, b = pair
    r = client.post(f"/v1/moderation/mutes/{a.user.id}", headers=auth(b.user))
    assert r.status_code < 300, r.text
    a.send([b])
    assert not [e for e in db.query(EventLog).all() if e.type == "notify" and e.payload["kind"] == "securemsg.new"]
    assert len(b.items()) == 1


def test_purge_sweeps_orphans_and_leftovers(pair, db, client):
    a, b = pair
    a.send([b])
    a.prove("approve", "x")
    db.query(SecuremsgDelivery).delete()
    db.query(SecuremsgChallenge).update({"expires_at": utcnow() - timedelta(minutes=1)})
    waiting = Phone(client, a.user).register()
    db.query(SecuremsgDevice).filter_by(id=waiting.id).update({"created_at": utcnow() - timedelta(days=31)})
    conv = a.post("/groups", {"user_ids": [b.user.id]}).json()["conv"]
    db.query(SecuremsgGroupMember).filter_by(user_id=b.user.id).update({"changed_at": utcnow() - timedelta(days=31)})
    db.commit()
    service.purge_expired(db)
    db.commit()
    assert _count(db, SecuremsgMessage) == _count(db, SecuremsgChallenge) == 0
    assert [d["device_id"] for d in a.me()] == [a.id]
    assert db.get(SecuremsgGroup, conv).version == 2 and _count(db, SecuremsgGroupMember) == 1


def test_purge_function_runs_while_the_module_is_off(pair, db, monkeypatch):
    from agora.core import release
    from agora.jobs import all_jobs

    a, b = pair
    a.send([b])
    db.query(SecuremsgDelivery).update({"expires_at": utcnow() - timedelta(seconds=1)})
    db.commit()
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    release.reload()
    try:
        assert not release.is_running("securemsg")
        job = next(j for j in all_jobs() if j.name == "securemsg.purge_expired")
        assert job.run(db, utcnow()) == 1
        assert api.export_user_data(db, a.user.id)["devices"]
        service.erase_user(db, a.user.id)
    finally:
        monkeypatch.undo()
        release.reload()


def test_export_and_erasure_cover_everything(client, pair, db):
    a, b = pair
    a.send([b])
    b.send([a])
    conv = a.post("/groups", {"user_ids": [b.user.id]}).json()["conv"]
    b.post("/groups/accept", {"conv": conv})
    out = api.export_user_data(db, a.user.id)
    assert out["devices"][0]["fingerprint"] == a.fpr and out["device_history"][0]["event"] == "added"
    assert out["groups"][0]["id"] == conv and out["waiting_for_me"] == out["sent_and_not_picked_up"] == 1
    assert "BEGIN PGP MESSAGE" not in str(out)
    a.prove("approve", "x")
    events.publish(db, "user.deleted", {"user_id": a.user.id})
    db.commit()
    db.expire_all()
    assert _count(db, SecuremsgMessage) == 0
    for table in TABLES:
        assert a.user.id not in str([[getattr(r, c.key) for c in table.__table__.columns] for r in db.query(table).all()]), table
    assert b.client.get(URL + "/groups", headers=auth(b.user)).json()["groups"][0]["owner_user_id"] == b.user.id


def test_report_attaches_only_what_the_member_chose(client, pair, db):
    from agora.modules.moderation.models import Report

    a, b = pair
    msg = {"conv": "conv-abcdefgh", "msg": "m" * 22, "sent": 1_800_000_000_000, "body": "a rude line"}
    r = b.post("/reports", {"user_id": a.user.id, "reason": "harassment", "note": "again", "messages": [msg]})
    assert r.status_code == 200, r.text
    rep = db.get(Report, r.json()["report_id"])
    assert (rep.target_user_id, rep.reporter_id, rep.reason) == (a.user.id, b.user.id, "harassment")
    assert "a rude line" in rep.details and "cannot check" in rep.details and "conv-abcdefgh" not in rep.details
    assert code(b.post("/reports", {"user_id": a.user.id, "reason": "spam", "messages": [{**msg, "body": "x" * 1600}]})) == "bad_message"
    assert b.post("/reports", {"user_id": "nobody", "reason": "spam"}).status_code == 404
    assert b.post("/reports", {"user_id": b.user.id, "reason": "spam"}).status_code == 400


def test_younger_or_unchecked_accounts_and_agents_are_refused(client, make_user):
    for user in (make_user(adult_confirmed=False), make_user(is_agent=True)):
        assert client.get(URL + "/config", headers=auth(user)).status_code == 403


def test_post_quantum_ciphertext_shape(client, make_user, connect, monkeypatch):
    monkeypatch.setenv("AGORA_SECUREMSG_PQ", "1")
    u, v = make_user(), make_user()
    connect(u, v)
    a, b = (Phone(client, x, protocol.Device(x.id)).register() for x in (u, v))
    bundles = {d["device_id"]: d["bundle"] for d in a.keys_of(v)["users"][v.id]}
    out = {**protocol.encrypt_message(a.key, "conv-abcdefgh", "hello", bundles, sent=1), "sender_device_id": a.id}
    for bad in ({"ciphertext": "bm90IGVuY3J5cHRlZA=="}, {"nonce": ""}, {"header": {**out["header"], "v": 2}},
                {"deliveries": [{"device_id": b.id, "wrapped_key": {**out["deliveries"][0]["wrapped_key"], "ct": "bm90ZQ=="}}]}):
        assert code(a.post("/messages", {**out, **bad})) == "bad_message"
    assert a.post("/messages", out).status_code == 200
    item = b.items()[0]
    sender = item["sender_device"]
    assert protocol.decrypt_message(b.key, item, {sender["device_id"]: sender["bundle"]})["body"] == "hello"


def test_cursor_round_trip():
    now = utcnow()
    assert mailbox._read_cursor(mailbox._cursor(now, "abc")) == (now, "abc")
