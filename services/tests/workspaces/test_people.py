"""What is left of a person after they leave, are demoted, banned or delete their account; keys, exports, access."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from agora.core import events, groups, sideeffects
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.modules.notifications.models import NotificationItem as Note
from agora.modules.workspaces import api, costs, exports, fairshare, lifecycle, mesh, people, service, states
from agora.modules.workspaces import storage as st
from agora.modules.workspaces.models import (
    MeshDevice,
    Sponsorship,
    UsageReport,
    Workspace,
    WorkspaceEvent,
    WorkspaceKey,
)
from tests.conftest import auth

from .conftest import pubkey
from .test_robust_lifecycle import T0, actions, kinds, running


@pytest.fixture(autouse=True)
def net(monkeypatch):
    m = mesh.FakeMeshProvider()
    mesh.set_mesh_provider(m)
    monkeypatch.setenv("AGORA_FLAG_WORKSPACE_SPONSORS", "1")
    monkeypatch.setenv("AGORA_FLAG_WORKSPACE_STORAGE", "1")
    yield m
    mesh.set_mesh_provider(None)


@pytest.fixture
def ws(db, team, pay, vps) -> Workspace:
    w = running(db, team, pay)
    db.commit()
    return w


def make_admin(db, ws, user) -> None:
    groups.set_role(db, ws.group_id, user.id, "admin") if hasattr(groups, "set_role") else setattr(
        groups.membership(db, ws.group_id, user.id), "role", "admin")
    db.flush()


def device(client, ws, user, label="laptop") -> str:
    r = client.post(f"/v1/workspaces/{ws.id}/mesh/devices", json={"label": label}, headers=auth(user))
    assert r.status_code == 201, r.text
    return r.json()["device_id"]


def test_leaving_takes_away_everything(client, db, team, ws, net):
    ben, ada = team["member"], team["admin"]
    make_admin(db, ws, ben)
    people.register_key(db, ws, ben.id, pubkey())
    costs.set_split(db, ws, ada.id, {"mode": "one_payer", "payer_id": ben.id})
    fairshare.add_sponsorship(db, ws, ben.id, ada.id, 500)
    exports.request_export(db, ws, ben.id)
    db.commit()
    dev = device(client, ws, ben)
    net.join(db.get(MeshDevice, dev).key_id, db.get(MeshDevice, dev).node_name)
    people.keys_applied(db, ws, ada.id)

    groups.remove_member(db, ws.group_id, ben.id)
    db.commit()
    db.expire_all()
    assert db.get(MeshDevice, dev).state == "revoked" and all(
        n.expired for n in net.list_nodes(ws.group_id) if n.name.startswith("d-"))
    assert not db.scalars(select(WorkspaceKey).where(WorkspaceKey.user_id == ben.id)).all()
    assert ws.keys_changed_at is not None and "workspaces.rekey" in kinds(db, ada)  # the old bundle still opens for Ben
    assert ws.billing_split == {"mode": "equal"} and costs.member_shares(db, ws) == {ada.id: 1200}
    assert not db.scalars(select(Sponsorship).where(Sponsorship.active.is_(True))).all()
    assert exports.list_for(db, ws, ada.id) == []
    assert client.get(f"/v1/workspaces/{ws.id}", headers=auth(ben)).status_code == 403


def test_custom_shares_lose_only_the_person_who_left(db, team, ws):
    costs.set_split(db, ws, team["admin"].id, {"mode": "custom", "shares": {team["admin"].id: 1, team["member"].id: 2}})
    people.member_left(db, ws.group_id, team["member"].id)
    assert ws.billing_split == {"mode": "custom", "shares": {team["admin"].id: 1}}


def test_demoted_admin_loses_the_recovery_key(db, team, ws):
    make_admin(db, ws, team["member"])
    people.register_key(db, ws, team["member"].id, pubkey())
    events.publish(db, "group.role_changed", {"group_id": ws.group_id, "user_id": team["member"].id, "role": "member"})
    assert {k.user_id for k in db.scalars(select(WorkspaceKey))} == {team["admin"].id}


def test_banned_account_is_cut_off_the_network(client, db, team, ws):
    dev = device(client, ws, team["member"])
    events.publish(db, "user.banned", {"user_id": team["member"].id})
    assert db.get(MeshDevice, dev).state == "revoked"


def test_deleted_account_leaves_no_trace_of_the_person(client, db, team, ws):
    ben = team["member"]
    device(client, ws, ben)
    fairshare.record_usage(db, ws, team["admin"].id, {ben.id: 3, team["admin"].id: 1})
    fairshare.add_sponsorship(db, ws, team["admin"].id, ben.id, 100)
    exports.request_export(db, ws, ben.id)
    db.commit()
    held = api.export_user_data(db, ben.id)
    assert held["devices"] and held["usage"] and held["sponsorships"] and held["export_requests"]

    groups.remove_member(db, ws.group_id, ben.id)
    events.publish(db, "user.deleted", {"user_id": ben.id})
    api.delete_user_data(db, ben.id)  # idempotent
    after = api.export_user_data(db, ben.id)
    after.pop("note")
    assert not any(after.values()), after
    for table in (MeshDevice, UsageReport, Sponsorship, WorkspaceEvent, Workspace):
        for row in db.scalars(select(table)):
            assert ben.id not in str({k: v for k, v in vars(row).items() if not k.startswith("_")})
    assert "device_key_issued" in actions(db, ws)  # the group keeps its history


def test_key_rules(client, db, team, ws):
    url, ada, ben = f"/v1/workspaces/{ws.id}/keys", auth(team["admin"]), auth(team["member"])
    assert client.delete(url + "/me", headers=ada).status_code == 409  # the last key
    assert client.put(url + "/me", json={"public_key": pubkey()}, headers=ben).status_code == 403
    r = client.put(url + "/me", json={"public_key": pubkey()}, headers=ada)
    assert r.status_code == 200 and r.json()["keys_changed_at"]
    f = client.get(url + "/recipients", headers=ada).json()
    assert f["content"].startswith("age1") and "agora-rekey" in f["apply_with"]
    assert client.get(url + "/recipients", headers=ben).status_code == 403
    assert client.post(url + "/applied", headers=ada).status_code == 200
    assert client.get(f"/v1/workspaces/{ws.id}", headers=ada).json()["keys_changed_at"] is None


def test_nobody_registers_a_key_for_somebody_else(db, team, pay, vps):
    make_admin(db, type("W", (), {"group_id": team["group"].id}), team["member"])
    with pytest.raises(BadRequest):
        service.create_workspace(db, team["group"].id, team["admin"].id, region="fra", plan="small-1c-2g",
                                 template="files", now=T0,
                                 admin_keys=[{"user_id": team["member"].id, "public_key": pubkey()}])


def test_one_open_export_request_and_its_end(db, team, ws):
    ben, ada = team["member"].id, team["admin"].id
    req = exports.request_export(db, ws, ben)
    assert exports.request_export(db, ws, ben).id == req.id
    assert len([k for k in kinds(db, team["admin"]) if k == "workspaces.export_requested"]) == 1
    with pytest.raises(NotFound):
        exports.cancel(db, ws, req.id, ada)
    with pytest.raises(Forbidden):
        exports.finish(db, ws, req.id, ben)
    assert exports.finish(db, ws, req.id, ada)["status"] == "done"
    assert "workspaces.export_done" in kinds(db, team["member"])
    with pytest.raises(Conflict):
        exports.finish(db, ws, req.id, ada)


ROUTES = [
    ("get", "", None), ("get", "/events", None), ("get", "/shares", None), ("get", "/usage", None),
    ("put", "/usage", {"usage": {}}), ("get", "/sponsors", None), ("get", "/exports", None),
    ("post", "/export", None), ("get", "/keys/recipients", None), ("post", "/keys/applied", None),
    ("delete", "/keys/me", None), ("put", "/keys/me", {"public_key": "x"}), ("put", "/upload-rules", {"rules": []}),
    ("get", "/upload-rules/config", None), ("put", "/agent-firewall", {"on": True}),
    ("put", "/billing-split", {"mode": "equal"}), ("put", "/shamir", {"k": 2, "n": 2}), ("post", "/resume", None),
    ("post", "/retry", None), ("post", "/end", None), ("post", "/end/cancel", None),
    ("post", "/end/confirm", {"confirm": "x"}), ("get", "/windows-sign-in", None), ("get", "/mesh/devices", None),
    ("post", "/mesh/devices", {}), ("delete", "/mesh/devices/x", None), ("get", "/storage", None),
    ("get", "/storage/objects", None), ("post", "/storage/upload-url", {"key": "a", "size": 1}),
    ("post", "/storage/download-url", {"key": "a"}), ("delete", "/storage/objects?key=a", None),
    ("post", "/sponsors", {"beneficiary_user_id": "x", "max_monthly_minor": 1}), ("post", "/sponsors/settle", None),
    ("delete", "/sponsors/x", None), ("post", "/exports/x/done", None), ("post", "/exports/x/cancel", None)]


def test_outsiders_cannot_tell_a_foreign_workspace_from_a_missing_one(client, team, ws):
    for method, path, body in ROUTES:
        kw = {"headers": auth(team["outsider"])} | ({"json": body} if body is not None else {})
        a = client.request(method, f"/v1/workspaces/{ws.id}{path}", **kw)
        b = client.request(method, f"/v1/workspaces/nope{path}", **kw)
        assert a.status_code == b.status_code == 403 and a.json() == b.json(), (method, path, a.text, b.text)


def test_my_workspaces_lists_groups_with_and_without(client, db, team, ws):
    g2 = groups.create_group(db, "Second", team["admin"].id, [], ai_policy="read")
    db.commit()
    rows = client.get("/v1/workspaces/mine", headers=auth(team["admin"])).json()["groups"]
    assert [(r["group_name"], r["workspace"] and r["workspace"]["id"]) for r in rows] == [
        ("Lab Group", ws.id), ("Second", None)]
    assert g2.id and client.get("/v1/workspaces/mine", headers=auth(team["outsider"])).json()["groups"] == []


def test_events_are_paged(client, db, team, ws):
    for i in range(5):
        states.audit(db, ws, f"note_{i}")
        db.flush()
    db.commit()
    url, h = f"/v1/workspaces/{ws.id}/events", auth(team["member"])
    last = client.get(url + "?limit=3", headers=h).json()
    assert [e["action"] for e in last["events"]] == ["note_2", "note_3", "note_4"] and last["more"]
    older = client.get(f"{url}?limit=2&before={last['events'][0]['id']}", headers=h).json()["events"]
    assert [e["action"] for e in older] == ["note_0", "note_1"]


# ---- sponsors and usage ----------------------------------------------------------------------------------------------

def test_usage_split_has_no_double_rounding(db, team, ws, make_user):
    ada, ben, cal = team["admin"].id, team["member"].id, make_user("Cal").id
    groups.add_member(db, ws.group_id, cal)
    ws.monthly_price_minor = 100_001
    costs.set_split(db, ws, ada, {"mode": "usage"})
    fairshare.record_usage(db, ws, ada, {ada: 1, ben: 1, cal: 1})
    assert sorted(costs.member_shares(db, ws).values()) == [33333, 33334, 33334]
    fairshare.record_usage(db, ws, ada, {ada: 5})  # a corrected report replaces the old one as a whole
    assert costs.member_shares(db, ws) == {ada: 100_001}
    for bad in (-1, 2_000_000_001):
        with pytest.raises(BadRequest):
            fairshare.record_usage(db, ws, ada, {ada: bad})
    with pytest.raises(BadRequest):
        fairshare.record_usage(db, ws, ada, {ada: 1}, period=9)


def test_two_sponsors_never_pay_more_than_the_share(db, team, ws, make_user, monkeypatch):
    from agora.modules.payments import api as payments

    paid = []
    monkeypatch.setattr(payments, "transfer_between_wallets",
                        lambda _db, src, dst, amount, memo, key, **_k: paid.append(amount) or True)
    ada, ben, cal = team["admin"].id, team["member"].id, make_user("Cal").id
    groups.add_member(db, ws.group_id, cal)
    costs.set_split(db, ws, ada, {"mode": "one_payer", "payer_id": ben})
    fairshare.add_sponsorship(db, ws, ada, ben, 1000)
    fairshare.add_sponsorship(db, ws, cal, ben, 1000)
    fairshare.settle_sponsors(db, ws, ada)
    assert paid == [1000, 200]


def test_sponsorships_are_private_to_the_two_and_the_admins(db, team, ws, make_user):
    ada, ben, cal = team["admin"].id, team["member"].id, make_user("Cal").id
    groups.add_member(db, ws.group_id, cal)
    s = fairshare.add_sponsorship(db, ws, ada, ben, 1000)
    assert fairshare.list_sponsorships(db, ws, cal) == []
    assert [x["id"] for x in fairshare.list_sponsorships(db, ws, ben)] == [s.id]
    with pytest.raises(NotFound):
        fairshare.revoke_sponsorship(db, ws, s.id, cal)
    row = db.scalars(select(WorkspaceEvent).where(WorkspaceEvent.action == "sponsorship_added")).one()
    assert "beneficiary" not in row.details  # every member reads the history


# ---- shared storage ----------------------------------------------------------------------------------------------------

@pytest.fixture
def mem():
    s = st.WorkspaceStorage(st.MemoryBackend(), quota_bytes=1000)
    st.set_storage(s)
    yield s
    st.set_storage(None)


def test_storage_pages_short_links_and_no_silent_overwrite(client, team, ws, mem):
    for i in range(5):
        mem.put(ws.id, f"files/f{i}", b"x")
    mem.put(ws.id, "houseexam/secret", b"x")
    base, h = f"/v1/workspaces/{ws.id}/storage", auth(team["member"])
    one = client.get(base + "/objects?limit=3", headers=h).json()
    two = client.get(f"{base}/objects?limit=3&cursor={one['next_cursor']}", headers=h).json()
    assert [o["key"] for o in one["objects"] + two["objects"]] == [f"f{i}" for i in range(5)]
    assert two["next_cursor"] is None
    up = client.post(base + "/upload-url", json={"key": "new", "size": 1, "expires": 3600}, headers=h).json()
    assert up["expires_in"] == 900  # a link cannot be taken back, so it never lives long
    clash = {"key": "f1", "size": 1, "overwrite": False}
    assert client.post(base + "/upload-url", json=clash, headers=h).status_code == 409


def test_storage_outage_is_a_503_and_the_clean_up_is_retried(client, db, team, ws, mem, monkeypatch):
    mem.put(ws.id, "files/a", b"x")

    def down(*_a, **_k):
        raise st.S3Error("s3 list -> 500 http://internal", 500, "x")

    monkeypatch.setattr(mem.backend, "list_objects", down)
    r = client.get(f"/v1/workspaces/{ws.id}/storage", headers=auth(team["member"]))
    assert r.status_code == 503 and "internal" not in r.text
    lifecycle.transition(db, ws, "ending", "ending_started")
    lifecycle.transition(db, ws, "ended", "wiped")
    db.commit()
    row = db.scalars(select(sideeffects.SideEffect).where(
        sideeffects.SideEffect.kind == "workspaces.destroy_storage")).one()
    assert row.status == "pending" and mem.backend.buckets
    monkeypatch.undo()
    st.set_storage(mem)
    sideeffects.drain(db)
    assert not mem.backend.buckets


def test_notifications_carry_no_names_and_open_the_workspace(db, team, ws):
    exports.request_export(db, ws, team["member"].id)
    notes = list(db.scalars(select(Note).where(Note.kind.like("workspaces.%"))))
    assert notes
    for n in notes:
        assert "Ben" not in n.body and "Ada" not in n.body
        assert n.data["link"] == f"/workspaces?w={ws.id}"
