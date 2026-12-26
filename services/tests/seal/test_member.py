"""What members can do with seals: who may see, approve, open, change and erase, and rules that cannot be skipped or stuck."""
from __future__ import annotations

import base64
from datetime import timedelta

import pytest

from agora.core import events
from agora.core.groups import create_group
from agora.core.ids import utcnow
from agora.core.models import User
from agora.modules.notifications.models import NotificationItem as Notification
from agora.modules.seal import api, member, policy
from agora.modules.seal.models import ChainEntry, Seal, SealPerson
from tests.conftest import auth

B64 = base64.b64encode(b"content").decode()


@pytest.fixture
def lab(db, make_user):
    o, a, b, x = (make_user(n) for n in ("Owner", "Ann", "Ben", "Outsider"))
    create_group(db, "Lab", o.id, [a.id, b.id])
    db.commit()
    return o, a, b, x


def _seal(client, who, rule=None, status=200, **kw):
    r = client.post("/v1/seal/payload", headers=auth(who), json={"payload_b64": B64, "title": "Draft", "note": "private",
                                                                 "release_policy": rule, **kw})
    assert r.status_code == status, r.text
    return r.json()


def _kinds(db, user):
    db.expire_all()
    return [n.kind for n in db.query(Notification).filter_by(user_id=user.id)]


def _soon(**kw):
    return (utcnow() + timedelta(**kw)).isoformat()


def test_two_of_three_opens_once_and_only_for_the_named(client, db, lab):
    o, a, b, x = lab
    s = _seal(client, o, {"type": "k_of_n", "approvers": [a.id, b.id], "k": 2})
    sid = s["seal_id"]
    seen = client.get(f"/v1/seal/{sid}", headers=auth(a)).json()
    assert seen["can_approve"] and seen["title"] == "Draft" and "private" not in str(seen) and seen["owner_name"] == "Owner"
    assert client.get("/v1/seal/shared", headers=auth(a)).json()[0]["seal_id"] == sid
    assert client.get("/v1/seal/shared", headers=auth(x)).json() == []
    for path in ("", "/proof", "/payload"):
        assert client.get(f"/v1/seal/{sid}{path}", headers=auth(x)).status_code == 404
    assert client.post(f"/v1/seal/{sid}/approve", headers=auth(x)).status_code == 404
    client.post(f"/v1/seal/{sid}/approve", headers=auth(a))
    assert client.post(f"/v1/seal/{sid}/approve", headers=auth(a)).json()["released"] is False  # twice is still one
    assert client.delete(f"/v1/seal/{sid}/approve", headers=auth(a)).json()["my_approval"] is None
    assert client.post(f"/v1/seal/{sid}/approve", headers=auth(b)).json()["released"] is False
    assert client.post(f"/v1/seal/{sid}/approve", headers=auth(a)).json()["released"] is True
    assert client.delete(f"/v1/seal/{sid}/approve", headers=auth(a)).status_code == 409
    assert client.get(f"/v1/seal/{sid}/payload", headers=auth(b)).json()["payload_b64"] == B64
    assert _kinds(db, b).count("seal.released") == 1 and _kinds(db, o).count("seal.released") == 1


def test_date_rule_opens_by_itself_and_not_before(client, db, lab):
    o, a, _b, _x = lab
    _seal(client, o, {"type": "all_of", "not_before": _soon(days=-1)}, status=400)
    sid = _seal(client, o, {"type": "all_of", "not_before": _soon(days=2), "recipients": [a.id]})["seal_id"]
    assert client.get(f"/v1/seal/{sid}", headers=auth(a)).status_code == 404  # not told before it opens
    assert client.get("/v1/seal/shared", headers=auth(a)).json() == [] and _kinds(db, a) == []
    assert member.run_due(db) == 0
    row = db.get(Seal, sid)
    row.release_policy = {**row.release_policy, "not_before": _soon(seconds=-1)}
    db.commit()
    assert member.run_due(db) == 1 and member.run_due(db) == 0
    db.commit()
    assert client.get(f"/v1/seal/{sid}/payload", headers=auth(a)).json()["payload_b64"] == B64
    assert _kinds(db, a) == ["seal.released"]


def test_check_in_rule_warns_first_and_never_opens_by_surprise(client, db, lab):
    o, a, _b, _x = lab
    sid = _seal(client, o, {"type": "inactivity", "inactive_days": 14, "recipients": [a.id]})["seal_id"]
    row = db.get(Seal, sid)
    row.release_policy = {**row.release_policy, "last_check_in": _soon(days=-400)}  # the server was off for a year
    db.commit()
    assert member.run_due(db) == 0 and _kinds(db, o) == ["seal.check_in_due"]  # warned, not opened
    assert member.run_due(db) == 0
    db.commit()
    r = client.post(f"/v1/seal/{sid}/check-in", headers=auth(o)).json()
    assert r["released"] is False and r["opens_after"] > _soon(days=13)
    row = db.get(Seal, sid)
    db.refresh(row)
    row.release_policy = {**row.release_policy, "last_check_in": _soon(days=-20), "warned_at": _soon(days=-4)}
    owner = db.get(User, o.id)
    owner.status = "banned"
    db.commit()
    assert member.run_due(db) == 0  # a banned owner cannot check in, so silence proves nothing
    db.refresh(row)
    row.release_policy = {**row.release_policy, "warned_at": _soon(days=-4)}
    owner.status = "active"
    db.commit()
    assert member.run_due(db) == 1
    db.commit()
    assert client.post(f"/v1/seal/{sid}/check-in", headers=auth(o)).status_code == 409


def test_departed_approver_can_be_replaced_but_a_present_one_cannot(client, db, lab):
    o, a, b, x = lab
    sid = _seal(client, o, {"type": "all_of", "approvers": [a.id]})["seal_id"]
    swap = {"old_user_id": a.id, "new_user_id": b.id}
    assert client.post(f"/v1/seal/{sid}/approvers/replace", headers=auth(o), json=swap).status_code == 409
    events.publish(db, "user.deleted", {"user_id": a.id})
    db.commit()
    view = client.get(f"/v1/seal/{sid}", headers=auth(o)).json()
    gone = view["approvers"][0]
    assert gone["gone"] and gone["user_id"].startswith("deleted-") and a.id not in str(view) and not view["released"]
    assert "seal.approver_gone" in _kinds(db, o)
    swap["old_user_id"] = gone["user_id"]
    assert client.post(f"/v1/seal/{sid}/approvers/replace", headers=auth(o), json={**swap, "new_user_id": x.id}).status_code == 400
    assert client.post(f"/v1/seal/{sid}/approvers/replace", headers=auth(b), json=swap).status_code == 404
    assert client.post(f"/v1/seal/{sid}/approvers/replace", headers=auth(o), json=swap).status_code == 200
    assert client.post(f"/v1/seal/{sid}/approve", headers=auth(b)).json()["released"] is True


@pytest.mark.parametrize("rule", [
    {"type": "whenever"}, {"type": "all_of"}, {"type": "all_of", "approvers": "abc"}, {"type": "all_of", "not_before": "soon"},
    {"type": "k_of_n", "approvers": ["A", "B"], "k": 0}, {"type": "k_of_n", "approvers": ["A"], "k": 2},
    {"type": "k_of_n", "approvers": ["A"], "k": True}, {"type": "inactivity", "inactive_days": 1, "recipients": ["A"]},
    {"type": "inactivity", "inactive_days": 30}, {"type": "all_of", "approvers": [f"u{i}" for i in range(21)]},
])
def test_unusable_rules_are_refused(client, lab, rule):
    _seal(client, lab[0], rule, status=422)


def test_people_must_be_reachable_and_not_oneself(client, db, lab):
    o, a, _b, x = lab
    for who in (x.id, o.id, "nobody"):
        _seal(client, o, {"type": "all_of", "approvers": [who]}, status=400)
    db.query(Seal).delete()
    from agora.modules.moderation import service as mod

    block = getattr(mod, "block", None) or mod.block_user
    block(db, a.id, o.id)
    db.commit()
    _seal(client, o, {"type": "all_of", "approvers": [a.id]}, status=400)


def test_time_without_zone_is_utc():
    p = policy.normalize({"type": "all_of", "approvers": ["a"], "not_before": "2030-01-01T10:00:00+02:00"})
    assert p["not_before"] == "2030-01-01T08:00:00+00:00"
    assert policy.parse_time("2030-01-01T10:00:00").utcoffset() == timedelta(0)


def test_seals_of_other_features_cannot_be_opened_from_here(client, db, lab):
    """An ideamarket or look-then-pay seal is owned by a member but governed by its own module."""
    o, a, _b, _x = lab
    s = api.seal_payload(db, o.id, b"answer", "look_then_pay", store_ciphertext=True,
                         release_policy={"type": "all_of", "approvers": [a.id]})
    db.commit()
    sid = s["seal_id"]
    assert client.post(f"/v1/seal/{sid}/approve", headers=auth(a)).status_code == 409
    assert client.get(f"/v1/seal/{sid}/payload", headers=auth(a)).status_code == 403
    assert client.delete(f"/v1/seal/{sid}", headers=auth(o)).status_code == 409
    api.approve_release(db, sid, a.id)
    assert api.is_released(db, sid)


def test_erase_leaves_only_what_the_chain_needs(client, db, lab):
    o, a, _b, _x = lab
    sid = _seal(client, o, {"type": "all_of", "approvers": [a.id]})["seal_id"]
    assert client.delete(f"/v1/seal/{sid}", headers=auth(a)).status_code == 404
    assert client.delete(f"/v1/seal/{sid}", headers=auth(o)).status_code == 204
    db.expire_all()
    row = db.get(Seal, sid)
    assert (row.ciphertext, row.wrapped_key, row.salt_sealed, row.meta, row.release_policy, row.owner_id) == \
        (None, None, None, {}, None, "deleted")
    assert db.query(ChainEntry).count() == 1 and db.query(SealPerson).count() == 0 and api.verify_chain(db)["ok"]
    for u in (o, a):
        assert client.get(f"/v1/seal/{sid}", headers=auth(u)).status_code == 404
    assert client.get("/v1/seal/mine", headers=auth(o)).json() == [] and "seal.withdrawn" in _kinds(db, a)
    assert client.get("/v1/seal/deleted", headers=auth("deleted")).status_code in (401, 403, 404)


def test_agents_seal_hashes_but_do_not_decide(client, db, lab, make_user):
    o = lab[0]
    bot = make_user("Bot", is_agent=True)
    h = {"sha256": "a" * 64}
    assert client.post("/v1/seal/hash", headers=auth(bot), json=h).status_code == 200
    r = client.post("/v1/seal/hash", headers=auth(bot), json={**h, "release_policy": {"type": "all_of", "approvers": [o.id]}})
    assert r.status_code == 403
    sid = _seal(client, o)["seal_id"]
    for method, path in (("post", f"{sid}/approve"), ("delete", sid), ("post", f"{sid}/check-in")):
        assert getattr(client, method)(f"/v1/seal/{path}", headers=auth(bot)).status_code == 403
    assert client.post("/v1/seal/payload", headers=auth(bot), json={"payload_b64": B64}).status_code == 403


def test_limits_and_kinds(client, lab, monkeypatch):
    o = lab[0]
    assert _seal(client, o, kind="collaboration_agreement")["kind"] == "generic"  # cannot pose as another feature's seal
    _seal(client, o, payload_b64="%%%", status=400)
    _seal(client, o, meta={"x": "y" * 5000}, status=400)
    monkeypatch.setattr(member, "MAX_STORED", 1)
    _seal(client, o, status=409)
    monkeypatch.setattr(member, "MAX_PAYLOAD", 3)
    _seal(client, o, status=400)
    assert len(client.get("/v1/seal/mine?limit=1", headers=auth(o)).json()) == 1
    assert client.get("/v1/seal/mine?limit=1&offset=1", headers=auth(o)).json() == []
    assert client.get("/v1/seal/mine?limit=0", headers=auth(o)).status_code == 422


def test_blocked_owner_disappears_from_my_list(client, db, lab):
    o, a, _b, _x = lab
    _seal(client, o, {"type": "all_of", "approvers": [a.id]})
    from agora.modules.moderation import service as mod

    (getattr(mod, "block", None) or mod.block_user)(db, a.id, o.id)
    db.commit()
    assert client.get("/v1/seal/shared", headers=auth(a)).json() == []


def test_export_lists_seals_that_name_me(client, db, lab):
    o, a, _b, _x = lab
    _seal(client, o, {"type": "all_of", "approvers": [a.id]})
    out = str(api.export_user_data(db, a.id))
    assert "approver" in out and "private" not in out and "salt" not in out.replace("salted", "")


def test_a_pause_of_the_feature_is_not_the_owners_silence(client, db, lab):
    """Warned a day before seals were switched off for 120 days: switching on again must not open it at once."""
    o, a, _b, _x = lab
    sid = _seal(client, o, {"type": "inactivity", "inactive_days": 14, "recipients": [a.id]})["seal_id"]
    row = db.get(Seal, sid)
    row.release_policy = {**row.release_policy, "last_check_in": _soon(days=-130), "warned_at": _soon(days=-121)}
    db.commit()
    api.on_switched_on(db, utcnow() - timedelta(days=120), utcnow())
    assert member.run_due(db) == 0
    db.commit()
    assert client.get(f"/v1/seal/{sid}", headers=auth(o)).json()["released"] is False
    assert _kinds(db, o) == []  # a full new period; the next warning comes in its time, by every channel
    assert db.get(Seal, sid).release_policy["warned_at"] is None
