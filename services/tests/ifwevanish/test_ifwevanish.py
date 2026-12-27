"""Server-held keys: the life of a deposit, who may do what, and the routes."""
import base64
from datetime import timedelta

import pytest
from fastapi import HTTPException

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.ifwevanish import material, release, service, watch
from agora.modules.ifwevanish.material import Protection
from agora.modules.seal import api as seal
from agora.modules.seal.models import Seal
from tests.conftest import auth
from tests.ifwevanish.helpers import COPY, KEY, KEY_B64, SHA, SHA2, WHERE, connect, notices, run_worker, world


def refused(status, fn, *a, **kw):
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    assert e.value.status_code == status, e.value.detail
    return e.value.detail


def to_releasable(db, w):
    run_worker(db, utcnow(), 46)
    assert w.d.state == "releasable"


def test_k_of_n_release_with_a_server_held_key(db, make_user):
    w = world(db, make_user)
    refused(409, release.approve_release, db, w.d.id, w.a1.id)  # nothing is due
    to_releasable(db, w)
    release.approve_release(db, w.d.id, w.a1.id)
    release.approve_release(db, w.d.id, w.a1.id)  # twice counts once
    assert w.d.state == "releasable"
    refused(404, release.key_for, db, w.d.id, w.cust.id)
    release.approve_release(db, w.d.id, w.a2.id)
    assert w.d.state == "released"
    got = release.key_for(db, w.d.id, w.cust.id)
    assert base64.b64decode(got["key_b64"]) == KEY and got["ciphertext_location"] == WHERE
    for u in (w.admin, w.a1, w.other):
        refused(404, release.key_for, db, w.d.id, u.id)
    assert notices(db, w.cust, "ifwevanish.released")


def test_agents_cannot_open_the_key_around_the_process(db, client, make_user):
    """They used to be approvers on the seal itself: k of them could read the key at any time, with no trigger."""
    w = world(db, make_user)
    for a in w.agents:
        assert client.post(f"/v1/seal/{w.d.key_seal_id}/approve", headers=auth(a)).status_code == 404
        assert client.get(f"/v1/seal/{w.d.key_seal_id}/payload", headers=auth(a)).status_code == 404


def test_an_older_deposit_whose_seal_names_the_agents_still_releases(db, make_user):
    w = world(db, make_user)
    old = seal.seal_payload(db, w.admin.id, KEY, "ifwevanish_key", {}, True,
                            {"type": "k_of_n", "approvers": [a.id for a in w.agents], "k": 2})
    w.d.key_seal_id = old["seal_id"]
    db.commit()
    to_releasable(db, w)
    release.approve_release(db, w.d.id, w.a1.id)
    release.approve_release(db, w.d.id, w.a3.id)
    assert base64.b64decode(release.key_for(db, w.d.id, w.cust.id)["key_b64"]) == KEY


@pytest.mark.parametrize("who", ["admin", "admin2", "member"])
def test_anyone_in_the_group_can_check_in_and_stop_a_release(db, make_user, who):
    w = world(db, make_user)
    release.declare_dissolution(db, w.d.id, w.cust.id, "registry shows struck off")
    assert w.d.state == "release_pending"
    service.heartbeat(db, w.d.id, getattr(w, who).id)
    assert w.d.state == "active" and w.d.trigger == {}
    assert "The depositor is still here: the release process stopped" in notices(db, w.cust)


def test_a_late_answer_still_stops_a_release_that_has_not_happened(db, make_user):
    w = world(db, make_user)
    to_releasable(db, w)
    release.approve_release(db, w.d.id, w.a1.id)
    service.heartbeat(db, w.d.id, w.member.id)
    assert w.d.state == "active"
    release.declare_dissolution(db, w.d.id, w.a2.id, "gone again")
    run_worker(db, utcnow(), 15)
    release.approve_release(db, w.d.id, w.a2.id)
    assert w.d.state == "releasable"  # the first approval did not carry over


def test_who_cannot_check_in(db, client, make_user):
    w = world(db, make_user)
    url = f"/v1/ifwevanish/deposits/{w.d.id}/heartbeat"
    bot = make_user("Bot", is_agent=True, owner_user_id=w.admin.id)
    w.group.ai_policy = "post"
    groups.add_member(db, w.group.id, bot.id)
    groups.remove_member(db, w.group.id, w.member.id)
    db.commit()
    assert client.post(url, json={}, headers=auth(w.a1)).status_code == 403
    assert client.post(url, json={}, headers=auth(w.other)).status_code == 404
    assert client.post(url, json={}, headers=auth(w.member)).status_code == 404  # left the group
    assert client.post(url, json={}, headers=auth(bot)).status_code == 403  # an AI agent is no sign of life
    assert client.post(url, json={"sha256": SHA2}, headers=auth(w.admin)).status_code == 422  # not silently ignored
    assert client.post(url, json={}, headers=auth(w.admin2)).status_code == 200


def test_reports_need_a_part_evidence_and_patience(db, make_user):
    w = world(db, make_user)
    refused(403, release.declare_dissolution, db, w.d.id, w.admin.id, "x")
    refused(404, release.declare_dissolution, db, w.d.id, w.other.id, "x")
    refused(400, release.declare_dissolution, db, w.d.id, w.a1.id, "   ")
    release.declare_dissolution(db, w.d.id, w.a1.id, "no answer for weeks")
    refused(409, release.declare_dissolution, db, w.d.id, w.a2.id, "same")
    service.heartbeat(db, w.d.id, w.admin.id)
    refused(409, release.declare_dissolution, db, w.d.id, w.a1.id, "again")  # answered: not again for two weeks
    release.declare_dissolution(db, w.d.id, w.a2.id, "someone else may still report")


def test_breach_is_answered_and_withdrawn_not_checked_in_away(db, make_user):
    w = world(db, make_user)
    refused(403, release.declare_breach, db, w.d.id, w.cust.id, "x")
    release.declare_breach(db, w.d.id, w.arb.id, "support obligations unmet")
    before = w.d.last_heartbeat_at
    service.heartbeat(db, w.d.id, w.admin.id)
    assert w.d.state == "release_pending" and service.aware(w.d.last_heartbeat_at) >= service.aware(before)
    refused(403, release.answer_breach, db, w.d.id, w.member.id, "we did")
    release.answer_breach(db, w.d.id, w.admin.id, "support resumed on Monday")
    assert w.d.trigger["answer"] and "The depositor answered the breach report" in notices(db, w.arb)
    refused(403, release.withdraw_breach, db, w.d.id, w.admin.id)
    release.withdraw_breach(db, w.d.id, w.arb.id)
    assert w.d.state == "active"


def test_an_arbiter_who_goes_takes_an_open_breach_along(db, make_user):
    w = world(db, make_user)
    release.declare_breach(db, w.d.id, w.arb.id, "support unmet")
    service.leave(db, w.d.id, w.arb.id, "arbiter")
    assert w.d.state == "active" and w.d.arbiter_id is None


def test_nothing_changes_while_a_release_is_open(db, make_user):
    w = world(db, make_user)
    release.declare_breach(db, w.d.id, w.arb.id, "support unmet")
    more = make_user()
    connect(db, w.admin, more)
    key = Protection(key_b64=KEY_B64)
    ids = [a.id for a in w.agents]
    refused(409, service.add_beneficiary, db, w.d.id, w.admin.id, more.id)
    refused(409, service.end_licence, db, w.d.id, w.admin.id, w.cust.id)
    refused(409, service.new_version, db, w.d.id, w.admin.id, SHA2, key, ids, 2, WHERE)
    refused(409, service.set_agents, db, w.d.id, w.admin.id, ids, 3)
    refused(409, service.update_settings, db, w.d.id, w.admin.id, challenge_days=90)
    refused(409, service.request_cancel, db, w.d.id, w.admin.id)


def test_a_recipient_added_after_a_release_gets_nothing(db, make_user):
    w = world(db, make_user)
    to_releasable(db, w)
    for a in (w.a1, w.a2):
        release.approve_release(db, w.d.id, a.id)
    connect(db, w.admin, w.other)
    refused(409, service.add_beneficiary, db, w.d.id, w.admin.id, w.other.id)


def test_licences_count_on_the_day_the_group_went_silent(db, make_user):
    w = world(db, make_user)
    lapsed, ends_later = make_user(), make_user()
    connect(db, w.admin, lapsed, ends_later)
    t0 = utcnow()
    service.add_beneficiary(db, w.d.id, w.admin.id, lapsed.id, active_until=t0 + timedelta(days=5))
    service.add_beneficiary(db, w.d.id, w.admin.id, ends_later.id, active_until=t0 + timedelta(days=35))
    to_releasable(db, w)  # silent from day 30, decided on day 44
    for a in (w.a1, w.a2):
        release.approve_release(db, w.d.id, a.id)
    refused(404, release.key_for, db, w.d.id, lapsed.id)
    assert release.key_for(db, w.d.id, ends_later.id)["key_b64"]


def test_an_agent_can_take_an_approval_back(db, make_user):
    w = world(db, make_user)
    to_releasable(db, w)
    release.approve_release(db, w.d.id, w.a1.id)
    release.withdraw_approval(db, w.d.id, w.a1.id)
    release.approve_release(db, w.d.id, w.a2.id)
    assert w.d.state == "releasable"


def test_new_version_destroys_the_old_key(db, make_user):
    w = world(db, make_user)
    old = w.d.key_seal_id
    service.new_version(db, w.d.id, w.admin2.id, SHA2, Protection(key_b64=base64.b64encode(b"L" * 32).decode()),
                        [a.id for a in w.agents], 2, WHERE, note="v2")
    assert w.d.version == 2 and w.d.key_seal_id != old and db.get(Seal, old).ciphertext is None
    assert seal.verify_hash(db, w.d.artifact_seal_id, SHA2)
    assert "Your group's deposit was replaced with a new version" in notices(db, w.admin)
    assert "A sealed deposit you are named on has a new version" in notices(db, w.cust)


def test_replacing_agents_keeps_the_sealed_key(db, make_user):
    w = world(db, make_user)
    new = make_user()
    refused(400, service.set_agents, db, w.d.id, w.admin.id, [w.a1.id, w.a2.id, new.id], 2)  # not connected
    connect(db, w.admin2, new)
    service.set_agents(db, w.d.id, w.admin2.id, [w.a1.id, w.a2.id, new.id], 2)
    assert "You are no longer a release agent for this deposit" in notices(db, w.a3)
    assert any("agents" in t for t in notices(db, w.member))  # one admin cannot do this quietly
    to_releasable(db, w)
    refused(404, release.approve_release, db, w.d.id, w.a3.id)
    release.approve_release(db, w.d.id, new.id)
    release.approve_release(db, w.d.id, w.a1.id)
    assert base64.b64decode(release.key_for(db, w.d.id, w.cust.id)["key_b64"]) == KEY


def test_cancelling_takes_a_week_and_another_admin_can_stop_it(db, make_user):
    w = world(db, make_user)
    refused(403, service.request_cancel, db, w.d.id, w.member.id)
    service.request_cancel(db, w.d.id, w.admin.id)
    assert "Your group's deposit will be cancelled in 7 days" in notices(db, w.admin2)
    assert any("cancelled" in t for t in notices(db, w.cust))
    service.undo_cancel(db, w.d.id, w.admin2.id)
    t0 = utcnow()
    assert run_worker(db, t0, 8) == []
    service.request_cancel(db, w.d.id, w.admin.id)
    assert run_worker(db, t0 + timedelta(days=8.5), 1) == ["cancelled"]
    assert w.d.state == "cancelled" and w.d.key_seal_id is None
    refused(409, service.heartbeat, db, w.d.id, w.admin.id)


def test_a_release_process_stops_a_cancellation(db, make_user):
    w = world(db, make_user)
    service.request_cancel(db, w.d.id, w.admin.id)
    release.declare_breach(db, w.d.id, w.arb.id, "cancelling to avoid the licence")
    assert w.d.cancel_at is None
    assert run_worker(db, utcnow(), 8) == []


def test_agents_accept_or_leave_and_the_depositor_hears(db, make_user):
    w = world(db, make_user)
    assert "agents_not_accepted" in service.people.health(db, w.d)["reasons"]
    for a in w.agents:
        service.accept_role(db, w.d.id, a.id)
    assert service.people.health(db, w.d)["reasons"] == []
    service.leave(db, w.d.id, w.a1.id, "agent")
    service.leave(db, w.d.id, w.a2.id, "agent")
    h = service.people.health(db, w.d)
    assert h["level"] == "broken" and "too_few_agents" in h["reasons"]
    assert "A release agent stepped down" in notices(db, w.admin)
    refused(404, service.accept_role, db, w.d.id, w.a1.id)


def test_who_may_be_named(db, make_user):
    w = world(db, make_user)
    young, blocked, robot = make_user(adult_confirmed=False), make_user(), make_user(is_agent=True)
    connect(db, w.admin, young, blocked, robot)
    from agora.modules.moderation import service as moderation

    moderation.block(db, blocked.id, w.admin.id)

    def make(agents, recipients=(), k=2, **kw):
        return service.create_deposit(db, w.admin.id, "T", SHA, Protection(key_b64=KEY_B64), agents, k,
                                      ciphertext_location=WHERE, group_id=w.group.id,
                                      recipients=[{"user_id": r} for r in recipients], **kw)

    same = {refused(400, make, [w.a1.id, bad]) for bad in (w.other.id, young.id, blocked.id, robot.id, "nobody")}
    assert len(same) == 1  # the answer does not say which reason it was
    refused(400, make, [w.a1.id, w.member.id])  # inside the group
    refused(400, make, [w.a1.id])
    refused(400, make, [w.a1.id, w.a2.id], k=1)
    refused(400, make, [w.a1.id, w.a2.id], [w.a1.id, w.a2.id])  # they would release it to themselves
    refused(400, make, [w.a1.id, w.a2.id], arbiter_id=w.member.id)
    refused(400, make, [w.a1.id, w.a2.id], heartbeat_days=2)
    assert make([w.a1.id, w.a2.id], [w.a1.id]).state == "active"


def test_material_must_be_findable_and_match(db, make_user):
    w = world(db, make_user)

    def make(sha=SHA, **kw):
        return service.create_deposit(db, w.admin.id, "T", sha, Protection(key_b64=KEY_B64), [w.a1.id, w.a2.id], 2, **kw)

    refused(400, make)  # no copy and no address
    refused(400, make, "zz", ciphertext_location=WHERE)
    refused(400, make, SHA2, ciphertext_b64=base64.b64encode(COPY).decode())
    refused(400, make, ciphertext_b64="A" * 900_004)
    d = make(ciphertext_b64=base64.b64encode(COPY).decode(), client_ref="same-form-1")
    assert make(ciphertext_b64=base64.b64encode(COPY).decode(), client_ref="same-form-1").id == d.id


def test_only_group_admins_deposit_and_manage(db, make_user):
    w = world(db, make_user)

    def make(actor):
        return service.create_deposit(db, actor.id, "T", SHA, Protection(key_b64=KEY_B64), [w.a1.id, w.a2.id], 2,
                                      ciphertext_location=WHERE, group_id=w.group.id)

    refused(403, make, w.member)
    refused(404, make, w.other)
    refused(403, service.update_settings, db, w.d.id, w.member.id, title="x")
    refused(404, service.update_settings, db, w.d.id, w.other.id, title="x")
    groups.remove_member(db, w.group.id, w.admin.id)  # the one who made it leaves: the group keeps it
    refused(404, service.update_settings, db, w.d.id, w.admin.id, title="x")
    service.update_settings(db, w.d.id, w.admin2.id, title="Renamed", heartbeat_days=60, arbiter_id="")
    assert w.d.title == "Renamed" and w.d.arbiter_id is None


def test_routes_roles_lists_and_flag(client, db, make_user, monkeypatch):
    w = world(db, make_user)
    url = f"/v1/ifwevanish/deposits/{w.d.id}"
    assert client.get(url, headers=auth(w.other)).status_code == 404
    assert client.get(url, headers=auth(w.other)).json() == client.get("/v1/ifwevanish/deposits/none",
                                                                      headers=auth(w.other)).json()
    cust = client.get(url, headers=auth(w.cust)).json()
    assert cust["your_role"] == "beneficiary" and "history" not in cust and cust["depositor_name"] == "Small Lab"
    assert "ciphertext_location" not in cust and "report_gone" in cust["can"]
    assert client.get(url, headers=auth(w.member)).json()["can"] == ["check_in"]
    boss = client.get(url, headers=auth(w.admin)).json()
    assert {"check_in", "manage"} <= set(boss["can"]) and boss["names"][w.a1.id] == "Agent1"
    assert boss["next_due_at"] and boss["health"]["agents_ready"] == 3
    for u, role in ((w.admin2, "company"), (w.member, "member"), (w.a1, "agent"), (w.arb, "arbiter"),
                    (w.cust, "beneficiary")):
        items = client.get("/v1/ifwevanish/deposits", headers=auth(u)).json()["items"]
        assert [i["your_roles"] for i in items] == [[role]], role
    assert client.get("/v1/ifwevanish/deposits", headers=auth(w.other)).json() == {"items": [], "next_offset": None}
    assert client.delete(f"{url}/beneficiaries/{w.cust.id}", headers=auth(w.admin)).json()["health"]["level"] == "broken"
    assert client.get("/v1/ifwevanish/deposits", headers=auth(w.cust)).json()["items"] == []
    monkeypatch.setenv("AGORA_FLAG_IFWEVANISH", "0")
    assert client.get(url, headers=auth(w.admin)).status_code == 404
    assert client.post("/v1/ifwevanish/deposits", json={}, headers=auth(w.admin)).status_code == 404


def test_the_list_is_paged_in_a_fixed_number_of_queries(db, make_user):
    from sqlalchemy import event

    from agora.modules.ifwevanish import views

    w = world(db, make_user)

    def count():
        n = []
        event.listen(db.get_bind(), "before_cursor_execute", lambda *a: n.append(1))
        page = views.list_for(db, w.a1.id, 0, 5)
        return len(n), page

    one, _ = count()
    for i in range(7):
        service.create_deposit(db, w.admin.id, f"T{i}", SHA, Protection(key_b64=KEY_B64), [w.a1.id, w.a2.id], 2,
                               ciphertext_location=WHERE)
    db.commit()
    db.expire_all()
    many, page = count()
    assert len(page["items"]) == 5 and page["next_offset"] == 5
    assert many <= one * 2 + 6  # listeners add up; the point is that it does not grow per row
    assert len(views.list_for(db, w.a1.id, 5, 5)["items"]) == 3


def test_deleted_accounts(db, make_user):
    from agora.modules.ifwevanish import api

    w = world(db, make_user)
    service.heartbeat(db, w.d.id, w.admin.id)
    db.commit()
    out = api.export_user_data(db, w.admin.id)
    assert out["deposits"][0]["title"] == "Model X" and "key" not in str(out["deposits"][0].keys() - {"key_seal_id"})
    assert api.export_user_data(db, w.a1.id)["release_agent_for"][0]["deposit_id"] == w.d.id
    assert api.export_user_data(db, w.cust.id)["recipient_of"][0]["licence_ref"] == "L-1"
    for u in (w.admin, w.a1, w.cust, w.arb):
        api.delete_user_data(db, u.id)
    db.commit()
    assert w.d.title == "Model X" and w.d.company_id == "deleted" and w.d.arbiter_id is None
    left = str([w.d.history, w.d.trigger, api.deposit_status(db, w.d.id, w.admin2.id)])
    assert not any(u.id in left for u in (w.admin, w.a1, w.cust, w.arb))
    assert api.export_user_data(db, w.cust.id)["recipient_of"] == []
    watch.check_heartbeats(db, utcnow())
    assert w.d.health == "broken" and notices(db, w.admin2, "ifwevanish.needs_care")


def test_deleting_the_person_behind_a_personal_deposit_keeps_the_promise(db, make_user):
    from agora.modules.ifwevanish import api

    w = world(db, make_user, group_id=None)
    api.delete_user_data(db, w.admin.id)
    seal.delete_user_data(db, w.admin.id)
    w.admin.status = "deleted"
    db.commit()
    assert w.d.title == "[deleted]"
    to_releasable(db, w)
    for a in (w.a1, w.a2):
        release.approve_release(db, w.d.id, a.id)
    assert base64.b64decode(release.key_for(db, w.d.id, w.cust.id)["key_b64"]) == KEY


def _older_seal(db, w):
    old = seal.seal_payload(db, w.admin.id, KEY, "ifwevanish_key", {}, True,
                            {"type": "k_of_n", "approvers": [a.id for a in w.agents], "k": 2})
    w.d.key_seal_id = old["seal_id"]
    db.commit()


@pytest.mark.parametrize("older", [False, True])
def test_the_key_only_opens_for_the_right_person_after_k_approvals(db, make_user, older):
    """Pen test 1: opening the key recorded every approval itself and trusted its caller for all the rest."""
    w = world(db, make_user)
    if older:
        _older_seal(db, w)
    everyone = [w.admin, w.a1, w.cust]
    for p in everyone:  # no release process at all
        refused(403, material.open_server_key, db, w.d, p.id)
    to_releasable(db, w)
    release.approve_release(db, w.d.id, w.a1.id)  # one of two
    for p in everyone:
        refused(403, material.open_server_key, db, w.d, p.id)
    assert not seal.is_released(db, w.d.key_seal_id)
    release.approve_release(db, w.d.id, w.a3.id)
    assert w.d.state == "released"
    assert material.open_server_key(db, w.d, w.cust.id) == KEY
    for p in (w.admin, w.a1, make_user("Stranger")):
        refused(403, material.open_server_key, db, w.d, p.id)
