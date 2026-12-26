"""Pilot Match: consent, terms, what each side sees, limits, the daily job and lifecycle."""
from datetime import timedelta

import pytest

from agora.core import events, groups
from agora.core.ids import utcnow
from agora.core.models import EventLog
from agora.modules.moderation import safety
from agora.modules.moderation import service as moderation
from agora.modules.pilotmatch import api, matching, upkeep
from agora.modules.pilotmatch.models import PMInvite, PMOptIn, PMPilot
from tests.conftest import auth

BASE = "/v1/pilotmatch"
PILOT = {"title": "Particle picker", "tool_description": "Picks particles in cryo-EM", "field": "structural biology",
         "requirements": "One GPU", "offers": {"free_access": True}, "target_labs": 2}


@pytest.fixture
def world(client, db, make_user, monkeypatch):
    monkeypatch.setattr(matching, "_people_boost", lambda *_: {})
    maker, admins = make_user("Maker"), [make_user(f"Admin{i}") for i in range(3)]
    labs = [groups.create_group(db, f"Cryo {i}", a.id, description="cryo-EM structural biology") for i, a in enumerate(admins)]
    db.commit()
    for a, g in zip(admins, labs, strict=True):
        assert client.put(f"{BASE}/groups/{g.id}/optin", json={}, headers=auth(a)).status_code == 200
    return maker, admins, labs


def make(client, maker, opened=True, **over):
    r = client.post(f"{BASE}/pilots", json={**PILOT, **over}, headers=auth(maker))
    assert r.status_code == 201, r.text
    p = r.json()
    if opened:
        r = client.post(f"{BASE}/pilots/{p['id']}/open", headers=auth(maker))
        assert r.status_code == 200, r.text
        p = r.json()
    return p


def invited(client, admins):
    """[(admin, invite id)] of the labs that got an invite."""
    boxes = [(a, client.get(f"{BASE}/inbox", headers=auth(a)).json()) for a in admins]
    return [(a, b[0]["invite_id"]) for a, b in boxes if b]


def act(client, user, iid, what, body=None):
    return client.post(f"{BASE}/invites/{iid}/{what}", json=body or {}, headers=auth(user))


ACCEPT = {"accept_terms": True}


def test_the_text_filter_applies(client, world, monkeypatch):
    from agora.modules.moderation import api as mod

    monkeypatch.setattr(mod, "check_text", lambda t: ("forbidden" not in t, ["test"]))
    for over in ({"title": "forbidden"}, {"offers": {"support": "forbidden"}}, {"data_terms": {"where_data_stays": "forbidden"}}):
        assert client.post(f"{BASE}/pilots", json={**PILOT, **over}, headers=auth(world[0])).status_code == 400


@pytest.mark.parametrize("over", [{"target_labs": 21}, {"offers": {"payment_minor": -1}}, {"offers": {"payment_minor": "x"}},
                                  {"offers": {"support": "x" * 501}}, {"title": "x" * 301}])
def test_bounds(client, world, over):
    assert client.post(f"{BASE}/pilots", json={**PILOT, **over}, headers=auth(world[0])).status_code == 422


def test_dates(client, world):
    late, early = (utcnow() + timedelta(days=20)).isoformat(), (utcnow() + timedelta(days=5)).isoformat()
    for over in ({"window_start": late, "window_end": early}, {"window_end": "2020-01-01T00:00:00Z"}):
        assert client.post(f"{BASE}/pilots", json={**PILOT, **over}, headers=auth(world[0])).status_code == 400


def test_payment_and_checks_wait_for_their_modules(client, world, monkeypatch):
    maker, admins, _ = world
    paid = {**PILOT, "offers": {"payment_minor": 5000}, "target_labs": 1}
    p = make(client, maker, **{k: paid[k] for k in ("offers", "target_labs")})
    monkeypatch.setenv("AGORA_FEATURE_ESCROW", "off")
    monkeypatch.setenv("AGORA_FEATURE_NEUTRALGROUND", "off")
    opts = client.get(f"{BASE}/options", headers=auth(maker)).json()
    assert opts["payment_available"] is False and "neutral_ground" not in opts["evaluations"]
    for body in (paid, {**PILOT, "data_terms": {"evaluation": "neutral_ground"}}):
        r = client.post(f"{BASE}/pilots", json=body, headers=auth(maker))
        assert r.status_code == 400 and "not available yet" in r.json()["detail"]
    # a paid pilot from before: the lab can still join, and is told that no payment is set up
    admin, iid = invited(client, admins)[0]
    assert act(client, admin, iid, "accept", ACCEPT).status_code == 200
    inv = client.get(f"{BASE}/invites/{iid}", headers=auth(admin)).json()
    assert inv["payment_set_up"] is False and inv["escrow_deal_id"] is None and p["status"] == "open"


def test_the_lab_sees_who_asks_and_both_keep_the_same_terms(client, world):
    maker, admins, _ = world
    p = make(client, maker, target_labs=1)
    admin, iid = invited(client, admins)[0]
    seen = client.get(f"{BASE}/invites/{iid}", headers=auth(admin)).json()
    assert (seen["maker_name"], seen["i_can_answer"], seen["agreement"]) == ("Maker", True, None)
    lab_copy = act(client, admin, iid, "accept", ACCEPT).json()["agreement"]
    mine = client.get(f"{BASE}/pilots/{p['id']}", headers=auth(maker)).json()
    copy = mine["labs"][0]["agreement"]
    assert copy["sha256"] == lab_copy["sha256"] and copy["requirements"] == "One GPU"
    assert admin.id not in str(mine)
    assert act(client, admin, iid, "accept", ACCEPT).status_code == 409


def test_only_a_draft_can_change(client, world):
    maker, admins, _ = world
    p = make(client, maker, opened=False)
    url = f"{BASE}/pilots/{p['id']}"
    assert client.put(url, json={**PILOT, "title": "New"}, headers=auth(maker)).json()["title"] == "New"
    assert client.put(url, json=PILOT, headers=auth(admins[0])).status_code == 404
    client.post(f"{url}/open", headers=auth(maker))
    assert client.put(url, json=PILOT, headers=auth(maker)).status_code == 409


def test_members_read_admins_answer_leavers_see_nothing(client, db, world, make_user):
    maker, admins, _labs = world
    make(client, maker, target_labs=1)
    admin, iid = invited(client, admins)[0]
    gid = db.get(PMInvite, iid).group_id
    member = make_user("Member")
    groups.add_member(db, gid, member.id)
    db.commit()
    assert client.get(f"{BASE}/invites/{iid}", headers=auth(member)).json()["i_can_answer"] is False
    assert act(client, member, iid, "accept", ACCEPT).status_code == 403
    act(client, admin, iid, "accept", ACCEPT)
    assert act(client, member, iid, "checkins", {"status": "on_track", "hours_spent": 2}).status_code == 201
    assert act(client, member, iid, "checkins", {"status": "on_track", "hours_spent": -1}).status_code == 422
    groups.remove_member(db, gid, member.id)
    db.commit()
    assert client.get(f"{BASE}/invites/{iid}", headers=auth(member)).status_code == 404
    assert act(client, member, iid, "checkins", {"status": "on_track"}).status_code == 404


def test_block_or_ban_hides_a_waiting_invite_but_not_a_signed_one(client, db, world):
    maker, admins, _ = world
    make(client, maker)
    (a, ia), (b, ib) = invited(client, admins)
    act(client, a, ia, "accept", ACCEPT)
    moderation.block(db, b.id, maker.id)
    maker.status = "banned"
    db.commit()
    assert client.get(f"{BASE}/inbox", headers=auth(b)).json() == []
    assert act(client, b, ib, "accept", ACCEPT).status_code == 404
    signed = client.get(f"{BASE}/invites/{ia}", headers=auth(a)).json()
    assert signed["agreement"] and signed["maker_name"] is None


def test_muted_maker_and_people_outside_the_cohort_are_not_told(client, db, world, monkeypatch):
    maker, admins, _ = world
    safety.mute(db, admins[0].id, maker.id)
    db.commit()
    monkeypatch.setenv("AGORA_FEATURE_PILOTMATCH", "labs")
    monkeypatch.setenv("AGORA_FEATURE_COHORT_PILOTMATCH", f"{maker.id},{admins[0].id},{admins[1].id}")
    p = make(client, maker)
    assert p["counts"]["invited"] == 1
    db.expire_all()
    told = [e.payload["user_id"] for e in db.query(EventLog).filter_by(type="notify") if e.payload["kind"] == "pilotmatch.invite"]
    assert told == [admins[1].id]
    assert not [e for e in db.query(EventLog) if "Particle picker" in str(e.payload)]  # the pilot stays out of events


def test_verdicts_are_listed_only_when_published(client, db, world):
    maker, admins, _ = world
    make(client, maker, target_labs=1)
    admin, iid = invited(client, admins)[0]
    act(client, admin, iid, "accept", ACCEPT)
    fb = {"outcome": "worked", "blockers": "private blocker", "publish_verdict": True, "verdict_text": " "}
    assert act(client, admin, iid, "feedback", fb).status_code == 400
    reader = next(a for a in admins if a is not admin)
    for publish, n in ((True, 1), (False, 0)):  # and a lab can take it back
        assert act(client, admin, iid, "feedback", {**fb, "verdict_text": "Good", "publish_verdict": publish}).status_code == 200
        got = client.get(f"{BASE}/verdicts", headers=auth(reader))
        assert len(got.json()) == n and "private blocker" not in got.text
    db.expire_all()
    assert len([e for e in db.query(EventLog).filter_by(type="notify") if e.payload["kind"] == "pilotmatch.feedback"]) == 1


def test_closing_ends_waiting_invites_only(client, world):
    maker, admins, _ = world
    p = make(client, maker)
    (a, ia), (b, ib) = invited(client, admins)
    act(client, a, ia, "accept", ACCEPT)
    c = client.post(f"{BASE}/pilots/{p['id']}/close", headers=auth(maker)).json()
    assert c["counts"]["expired"] == 1 and c["counts"]["accepted"] == 1
    assert act(client, b, ib, "accept", ACCEPT).status_code == 409
    assert act(client, a, ia, "feedback", {"outcome": "worked"}).status_code == 200
    assert client.post(f"{BASE}/pilots/{p['id']}/open", headers=auth(maker)).status_code == 409


def test_daily_job(client, db, world):
    maker, admins, _ = world
    end = utcnow() + timedelta(days=30)
    p = make(client, maker, window_end=end.isoformat())
    a, ia = invited(client, admins)[0]
    act(client, a, ia, "accept", ACCEPT)
    later = utcnow() + timedelta(days=15)
    got = api.tick(db, later)
    assert got["expired"] == 1 and got["invited"] == 1  # the lab that never answered is replaced by the third
    assert api.tick(db, later) == {"closed": 0, "expired": 0, "invited": 0, "reminded": 0}
    assert api.tick(db, end - timedelta(days=2))["reminded"] == 1
    assert api.tick(db, end + timedelta(days=1)) == {"closed": 1, "expired": 0, "invited": 0, "reminded": 0}
    assert db.get(PMPilot, p["id"]).status == "closed"
    from agora.jobs import all_jobs

    assert any(j.name == "pilotmatch.tick" and j.available for j in all_jobs())


def test_erasure_of_a_lab_admin_keeps_the_labs_agreement(client, db, world):
    maker, admins, _ = world
    make(client, maker, target_labs=1)
    admin, iid = invited(client, admins)[0]
    act(client, admin, iid, "accept", ACCEPT)
    assert api.export_user_data(db, admin.id)["lab_settings"]
    events.publish(db, "user.deleted", {"user_id": admin.id})
    db.expire_all()
    inv = db.get(PMInvite, iid)
    assert inv.accepted_by is None and inv.agreement["sha256"] and admin.id not in str(inv.agreement)
    assert admin.id not in {o.set_by for o in db.query(PMOptIn)}


def test_metrics_and_lab_settings(client, db, world):
    maker, admins, _labs = world
    make(client, maker)
    assert client.get(f"{BASE}/metrics", headers=auth(maker)).status_code == 403
    m = client.get(f"{BASE}/metrics", headers=auth(maker, "moderator")).json()
    assert m["labs_invited"] == 2 and m == upkeep.metrics(db)
    row = client.get(f"{BASE}/groups", headers=auth(admins[0])).json()
    assert row[0]["name"] == "Cryo 0" and row[0]["enabled"] is True
    assert client.get(f"{BASE}/groups", headers=auth(maker)).json() == []
