"""Lifecycle robustness: unclear answers, failed wipes, snapshots, vanished servers, prices, one live workspace."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from agora.core import groups, sideeffects
from agora.core.config import get_settings
from agora.core.errors import BadRequest, Conflict
from agora.core.models import Group
from agora.modules.notifications.models import NotificationItem as Note
from agora.modules.workspaces import billing, ending, governed, lifecycle, mesh, providers, provision, service
from agora.modules.workspaces.manual import ManualProvider
from agora.modules.workspaces.models import OperatorTask, Workspace, WorkspaceEvent
from agora.modules.workspaces.providers import ProviderError, Snapshot
from tests.conftest import auth

from .conftest import create_body, pubkey

T0 = datetime(2026, 12, 1, tzinfo=UTC)
DAY = timedelta(days=1)


def order(db, team, **kw):
    a = team["admin"]
    args = {"region": "fra", "plan": "small-1c-2g", "template": "files", "now": T0,
            "admin_keys": [{"user_id": a.id, "public_key": pubkey()}]} | kw
    return service.create_workspace(db, team["group"].id, a.id, **args)


def running(db, team, pay, months: int = 1, **kw):
    pay.fund(team["group"].id, 1200 * months)
    ws = order(db, team, **kw)
    sideeffects.drain(db)
    lifecycle.tick(db, T0)
    assert ws.state == "active"
    return ws


def actions(db, ws) -> list[str]:
    return [e.action for e in db.scalars(select(WorkspaceEvent).where(WorkspaceEvent.workspace_id == ws.id)
                                         .order_by(WorkspaceEvent.created_at))]


def kinds(db, user) -> list[str]:
    return list(db.scalars(select(Note.kind).where(Note.user_id == user.id)))


class Unclear(ProviderError):
    ambiguous = True


def test_unclear_answer_never_rents_a_second_server(db, team, pay, vps, monkeypatch):
    """The provider rented the server but the answer got lost, and it lists the new server only later."""
    real_create, real_find = vps.create_instance, vps.find_by_label

    def lost(*a, **kw):
        real_create(*a, **kw)
        raise Unclear("timeout")

    monkeypatch.setattr(vps, "create_instance", lost)
    monkeypatch.setattr(vps, "find_by_label", lambda label: None)
    pay.fund(team["group"].id, 1200)
    ws = order(db, team)
    now = datetime.now(UTC)
    sideeffects.drain(db)
    assert ws.state == "provisioning" and ws.instance_id is None and len(vps.instances) == 1
    lifecycle.tick(db, now + timedelta(minutes=2))  # still not listed: wait, do not order again
    assert len(vps.instances) == 1
    monkeypatch.setattr(vps, "find_by_label", real_find)
    lifecycle.tick(db, now + timedelta(minutes=4))
    assert ws.instance_id in vps.instances and len(vps.instances) == 1


def test_clear_refusal_fails_and_ending_gives_the_money_back(db, team, pay, vps):
    vps.fail_create = True
    pay.fund(team["group"].id, 1200)
    ws = order(db, team)
    sideeffects.drain(db)
    assert ws.state == "failed" and "workspaces.failed" in kinds(db, team["admin"])
    details = next(e.details for e in db.scalars(select(WorkspaceEvent)) if e.action == "provision_failed")
    assert details == {"reason": "provider_refused"}  # members never read the provider's own error text
    wallet = f"w-group-{team['group'].id}"
    assert pay.balances[wallet] == 0
    ending.request_end(db, ws, team["admin"].id)
    ending.confirm_end(db, ws, team["admin"].id, "Lab Group")
    sideeffects.drain(db)
    assert ws.state == "ended" and pay.balances[wallet] == 1200


def test_failed_wipe_is_retried_until_the_server_is_gone(db, team, pay, vps, monkeypatch):
    ws = running(db, team, pay)
    vps.snapshot(ws.instance_id, "extra")

    def down(_iid):
        raise ProviderError("down")

    monkeypatch.setattr(vps, "destroy", down)
    ending.request_end(db, ws, team["admin"].id)
    ending.confirm_end(db, ws, team["admin"].id, "Lab Group")
    sideeffects.drain(db)
    lifecycle.tick(db, T0 + DAY)
    assert ws.state == "ending" and vps.instances  # not called wiped while it still runs and costs money
    assert ws.live_key and any(r["id"] == ws.id for r in ending.needs_attention(db, datetime.now(UTC) + DAY))
    monkeypatch.undo()
    providers.set_provider(vps)
    lifecycle.tick(db, T0 + DAY)
    assert ws.state == "ended" and not vps.instances and not vps.snapshots and ws.live_key is None


def test_an_ended_server_is_destroyed_while_the_module_is_off(db, team, pay, vps, monkeypatch):
    from agora import jobs
    from agora.core import release

    ws = running(db, team, pay)
    ending.request_end(db, ws, team["admin"].id)
    ending.confirm_end(db, ws, team["admin"].id, "Lab Group")
    monkeypatch.setenv("AGORA_FEATURE_WORKSPACES", "off")
    release.reload()
    try:
        sideeffects.drain(db)
        assert ws.state == "ending" and vps.instances  # the ordinary route is held
        found = {j.name: j for j in jobs.all_jobs()}
        assert not release.job_allowed(found["workspaces.tick"])
        assert release.job_allowed(found["workspaces.finish_ended"])
        found["workspaces.finish_ended"].run(db, T0 + DAY)
        assert ws.state == "ended" and not vps.instances and not vps.snapshots
    finally:
        monkeypatch.undo()
        release.reload()


def test_the_protective_job_leaves_live_workspaces_alone(db, team, pay, vps):
    ws = running(db, team, pay)
    before = (ws.state, ws.paid_until, len(vps.instances))
    assert lifecycle.finish_ended(db, T0 + 90 * DAY) == 0
    assert (ws.state, ws.paid_until, len(vps.instances)) == before


def test_ending_can_be_withdrawn_and_an_old_vote_then_does_nothing(db, team, pay, vps):
    ws = running(db, team, pay)
    a = team["admin"].id
    ending.request_end(db, ws, a)
    ws.end_proposal_id = "prop-1"
    ending.cancel_end(db, ws, a)
    out = ending.on_end_vote(db, {"id": "prop-1", "group_id": ws.group_id, "payload": {"workspace_id": ws.id}})
    assert out["ok"] is False and ws.state == "active"
    with pytest.raises(Conflict):
        ending.confirm_end(db, ws, a, "Lab Group")


def test_withdrawing_closes_the_vote(db, team, pay, vps, monkeypatch):
    """Else the group goes on voting about something that can no longer happen."""
    from agora.modules.governance import api as gov
    ws = running(db, team, pay)
    a = team["admin"].id
    monkeypatch.setattr(governed, "governance", lambda: gov)
    vote = ending.request_end(db, ws, a)["proposal"]["id"]
    assert ending.end_info(db, ws)["how"] == "vote"
    ending.cancel_end(db, ws, a)
    assert gov.vote_result(db, vote)["status"] == "cancelled"
    again = ending.request_end(db, ws, a)["proposal"]["id"]
    assert again != vote and ws.state == "active"
    monkeypatch.setattr(gov, "vote_result", lambda *_: {"status": "passed"})  # passed, but the wipe was refused
    assert ending.end_info(db, ws) is None  # not "the group is voting" for ever


def test_pause_waits_for_the_snapshot_and_takes_only_one(db, team, pay, vps, monkeypatch):
    ws = running(db, team, pay, grace_days=2)

    def slow(iid, text):
        vps.calls.append(("snapshot", iid))
        vps.snapshots["s1"] = Snapshot("s1", iid, text, "pending")
        return "s1"

    monkeypatch.setattr(vps, "snapshot", slow)
    lifecycle.tick(db, T0 + 30 * DAY)
    assert ws.state == "grace"
    lifecycle.tick(db, T0 + 32 * DAY)
    lifecycle.tick(db, T0 + 32 * DAY + timedelta(minutes=5))
    assert ws.state == "grace" and not [c for c in vps.calls if c[0] == "halt"]
    vps.snapshots["s1"].status = "complete"
    lifecycle.tick(db, T0 + 32 * DAY + timedelta(minutes=10))
    assert ws.state == "paused" and ws.snapshot_ids == ["s1"]
    assert len([c for c in vps.calls if c[0] == "snapshot"]) == 1


def test_a_snapshot_that_keeps_failing_ends_in_an_honest_pause(db, team, pay, vps, monkeypatch):
    ws = running(db, team, pay, grace_days=1)

    def broken(*_a):
        raise ProviderError("no space")

    monkeypatch.setattr(vps, "snapshot", broken)
    for d in (30, 31):
        lifecycle.tick(db, T0 + d * DAY)
    assert ws.state == "grace"
    lifecycle.tick(db, T0 + 33 * DAY)
    assert ws.state == "paused" and ws.instance_id in vps.instances
    last = db.scalars(select(Note).where(Note.kind == "workspaces.paused")).first()
    assert "could not make a snapshot" in last.body and "was taken" not in last.body


def test_a_server_that_vanished_stops_costing_money(db, team, pay, vps):
    ws = running(db, team, pay, months=3)
    vps.instances.clear()
    lifecycle.tick(db, T0 + DAY)
    assert ws.state == "failed" and "server_missing" in actions(db, ws)
    lifecycle.tick(db, T0 + 40 * DAY)
    assert len(pay.charges) == 1
    lifecycle.transition(db, ws, "awaiting_funds", "retry")
    lifecycle.try_fund_and_start(db, ws, T0 + 2 * DAY)
    assert ws.state == "provisioning" and len(pay.charges) == 1  # the paid month is used, not charged again


def test_unpaid_order_is_dropped_after_sixty_days(db, team, pay, vps):
    ws = order(db, team)
    assert ws.state == "awaiting_funds"
    lifecycle.tick(db, datetime.now(UTC) + 59 * DAY)
    assert ws.state == "awaiting_funds"
    lifecycle.tick(db, datetime.now(UTC) + 61 * DAY)
    assert ws.state == "ended" and not vps.instances and "workspaces.order_expired" in kinds(db, team["admin"])
    assert order(db, team).id != ws.id  # the group can order again


def test_archived_or_empty_group_is_not_charged_again(db, team, pay, vps):
    ws = running(db, team, pay, months=5)
    db.get(Group, ws.group_id).status = "archived"
    lifecycle.tick(db, T0 + 30 * DAY)
    assert ws.state == "grace" and len(pay.charges) == 1
    with pytest.raises(Conflict):
        ending.staff_end(db, ws, "clean-up")  # members are still there: they decide


def test_staff_may_end_only_a_workspace_nobody_is_left_in(client, db, team, pay, vps):
    ws = running(db, team, pay)
    db.commit()
    staff = auth(team["outsider"], "admin")
    url = f"/v1/workspaces/admin/workspaces/{ws.id}/end"
    assert client.post(url, json={"reason": "x"}, headers=staff).status_code == 409
    for u in ("member", "admin"):
        groups.remove_member(db, ws.group_id, team[u].id)
    db.commit()
    listed = client.get("/v1/workspaces/admin/attention", headers=staff).json()["workspaces"]
    assert [(r["id"], r["nobody_left"]) for r in listed] == [(ws.id, True)]
    assert client.post(url, json={"reason": "group is empty"}, headers=staff).status_code == 200
    db.expire_all()
    assert ws.state == "ended" and not vps.instances
    assert client.get("/v1/workspaces/admin/attention", headers=auth(team["admin"])).status_code == 403


def test_a_server_that_staff_wipe_leaves_the_list_unless_the_wipe_hangs(db, team, pay, vps):
    ws = running(db, team, pay)
    for u in ("member", "admin"):
        groups.remove_member(db, ws.group_id, team[u].id)
    ending.staff_end(db, ws, "group is empty")  # the wipe itself runs after commit
    now = datetime.now(UTC)
    assert ws.state == "ending" and ending.needs_attention(db, now) == []
    assert [r["id"] for r in ending.needs_attention(db, now + provision.SLOW + DAY)] == [ws.id]


def test_one_live_workspace_per_group_in_the_database(db, team, pay, vps, monkeypatch):
    ws = order(db, team)
    with pytest.raises(Conflict):
        order(db, team)
    monkeypatch.setattr(service, "live_workspace_for_group", lambda *_a: None)  # both requests looked at once
    with pytest.raises(Conflict):
        order(db, team)
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(Workspace(group_id="other", live_key=ws.live_key, created_by="x", region="r", plan="p", template="t",
                         monthly_price_minor=1))
        db.flush()


# ---- Windows and prices -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("provider_minor", "ours"), [(1000, 1200), (1001, 1201), (1003, 1204), (1, 1), (3, 4)])
def test_windows_price_is_the_provider_price_plus_a_fifth(provider_minor, ours):
    assert billing.windows_price(provider_minor) == ours


def test_windows_order(client, team, pay, vps):
    g, h = team["group"].id, auth(team["admin"])
    url = f"/v1/workspaces/groups/{g}"
    body = create_body(team["admin"].id, os="windows")
    assert client.post(url, json=body, headers=h).status_code == 400  # upload rules are for Linux
    body["upload_rules"] = []
    assert client.post(url, json=body | {"expected_price_minor": 1200}, headers=h).status_code == 409
    pay.fund(g, 1440)
    ws = client.post(url, json=body | {"expected_price_minor": 1440}, headers=h).json()
    assert ws["os"] == "windows" and ws["monthly_price_minor"] == 1440
    inst = next(iter(vps.instances.values()))
    assert inst["os"] == "windows" and inst["user_data"] == ""
    plans = client.get("/v1/workspaces/catalog", headers=h).json()["plans"]
    assert plans[0]["windows_price_minor"] == 1440


def test_vultr_does_not_offer_windows():
    from agora.modules.workspaces.vultr import VultrProvider, cents

    assert VultrProvider.windows is False
    assert [cents(x) for x in (2.5, 0.005, 28.35, "nan", None)] == [250, 1, 2835, 0, 0]


def test_operator_seals_the_windows_sign_in(client, db, team, pay):
    pay.fund(team["group"].id, 5000)
    ws = order(db, team, region="is-rey", plan="manual-small", provider="manual", os_kind="windows")
    db.commit()
    task = db.scalars(select(OperatorTask)).one()
    assert task.details["recipients"][0].startswith("age1")
    staff, url = auth(team["outsider"], "admin"), f"/v1/workspaces/admin/operator-tasks/{task.id}/complete"
    assert client.post(url, json={"sealed_credentials": "password: hunter2"}, headers=staff).status_code == 400
    sealed = "-----BEGIN AGE ENCRYPTED FILE-----\nabc\n-----END AGE ENCRYPTED FILE-----"
    done = {"main_ip": "198.51.100.9", "sealed_credentials": sealed}
    assert client.post(url, json=done, headers=staff).status_code == 200
    assert client.post(url, json=done, headers=staff).status_code == 409
    db.expire_all()
    lifecycle.tick(db, T0)
    db.commit()
    signin = f"/v1/workspaces/{ws.id}/windows-sign-in"
    got = client.get(signin, headers=auth(team["admin"])).json()
    assert got["address"] == "198.51.100.9" and got["sealed_credentials"] == sealed
    assert client.get(signin, headers=auth(team["member"])).status_code == 403


def test_operator_tasks_are_not_repeated_and_the_wipe_waits_for_them(db, team, pay):
    pay.fund(team["group"].id, 5000)
    ws = order(db, team, region="is-rey", plan="manual-small", provider="manual")
    service.complete_task(db, db.scalars(select(OperatorTask)).one().id, "s", {"status": "running", "main_ip": "x"})
    lifecycle.tick(db, T0)
    ending.request_end(db, ws, team["admin"].id)
    ending.confirm_end(db, ws, team["admin"].id, "Lab Group")
    for i in range(3):
        lifecycle.tick(db, T0 + timedelta(minutes=i))
    todo = db.scalars(select(OperatorTask).where(OperatorTask.status == "pending")).all()
    assert [t.action for t in todo] == ["destroy"] and ws.state == "ending"
    service.complete_task(db, todo[0].id, "s", {})
    lifecycle.tick(db, T0 + DAY)
    assert ws.state == "ended"
    assert ManualProvider(db, ws.id).find_by_label(provision.instance_label(ws)) is None


# ---- production never pretends ---------------------------------------------------------------------------------------------

def test_fake_provider_and_fake_network_are_refused_in_production(db, monkeypatch):
    monkeypatch.setattr(type(get_settings()), "is_production", property(lambda _s: True))
    with pytest.raises(ProviderError):
        providers.get_provider("fake", db)
    with pytest.raises(mesh.MeshError):
        mesh.get_mesh_provider()


def test_unknown_provider_is_not_the_fake(db):
    with pytest.raises(ProviderError):
        providers.get_provider("nope", db)


def test_switching_the_agent_firewall_off_needs_a_reason_and_is_logged(client, db, team, pay, vps):
    with pytest.raises(BadRequest):
        order(db, team, agent_firewall=False)
    pay.fund(team["group"].id, 1200)
    ws = order(db, team)
    db.commit()
    url, h = f"/v1/workspaces/{ws.id}/agent-firewall", auth(team["admin"])
    assert client.get(f"/v1/workspaces/{ws.id}", headers=h).json()["agent_firewall"]["on"] is True
    assert client.put(url, json={"on": False}, headers=h).status_code == 400
    r = client.put(url, json={"on": False, "reason": "we run no agents"}, headers=h)
    assert r.status_code == 200 and "wall-e off" in r.json()["apply_with"]
    assert client.put(url, json={"on": True}, headers=auth(team["member"])).status_code == 403
    db.expire_all()
    assert "agent_firewall_off" in actions(db, ws)
