"""What strangers can learn, what the owner sees, and what is left after an account is deleted."""
from __future__ import annotations

import pytest

from agora.core import events
from agora.core import groups as core_groups
from agora.modules.passport import api, page
from agora.modules.passport.models import Allowance, PassportPrefs, PassportTest, SpendRecord, StandingTerms
from tests.conftest import auth

from .helpers import V, allow, block, decide, mkagent, spend

OFFER = {"request_type": "dataset question", "price_minor": 500, "currency": "USD", "response_hours": 48}


def pen(monkeypatch, name):
    from agora.modules.profile import api as profile

    monkeypatch.setattr(profile, "persona_for", lambda db, uid: {"pen_name": name, "badges": []} if name else None)


def use_pen_name(client, owner, a):
    return client.put(f"{V}/agents/{a['id']}/prefs", json={"owner_display": "pen_name"}, headers=auth(owner))


def test_pen_name_never_falls_back_to_the_real_name(client, make_user, monkeypatch):
    o = make_user("Mara Quill")
    a = mkagent(client, o)
    pen(monkeypatch, None)
    assert use_pen_name(client, o, a).status_code == 400  # there is no pen name to show
    pen(monkeypatch, "Quark")
    assert use_pen_name(client, o, a).status_code == 200
    pen(monkeypatch, None)  # switched off later
    doc = client.get(f"{V}/{a['id']}").json()
    assert doc["owner"] == {"kind": "hidden", "name": "An Agora member"} and "Quill" not in str(doc)


def test_an_agent_named_after_its_owner_does_not_undo_the_pen_name(client, make_user, monkeypatch):
    o = make_user("Mara Quill")
    a = mkagent(client, o, name="mara's helper")
    assert client.get(f"{V}/{a['id']}").json()["name"] == "mara's helper"
    pen(monkeypatch, "Quark")
    copy = client.get(f"{V}/{a['id']}").json()
    use_pen_name(client, o, a)
    doc = client.get(f"{V}/{a['id']}").json()
    assert doc["name"] == "Quark: AI agent"
    assert "mara" not in client.get(f"{V}/{a['id']}?format=html").text.lower()
    # copies that show the real name stop counting
    assert client.post(f"{V}/verify", json={"passport": copy}).json()["verdict"] == "withdrawn"


def test_html_page_escapes_everything_and_forbids_scripts(client, db, make_user):
    evil = "<script>alert(1)</script>\"'&"
    o = make_user("<img src=x onerror=alert(2)>")
    a = mkagent(client, o, name=evil)
    api.record_test(db, a["id"], "<b>k</b>", "<svg/onload=1>", "<i>pass</i>", agent_version="<u>1</u>")
    db.commit()
    r = client.get(f"{V}/{a['id']}?format=html")
    for raw in ("<script", "<img", "<svg", "<i>", "<u>", "onerror=alert(2)>"):
        assert raw not in r.text
    assert "&lt;script&gt;" in r.text
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src" not in csp and "unsafe" not in csp
    assert r.headers["x-robots-tag"].startswith("noindex") and r.headers["cache-control"] == "no-store"


def test_names_cannot_hide_direction_tricks(client, make_user):
    a = mkagent(client, make_user(), name="Safe\u202egnp.exe\n\x07 bot")
    assert client.get(f"{V}/{a['id']}").json()["name"] == "Safegnp.exe bot"


def test_every_scope_an_agent_can_have_has_plain_words():
    from agora.modules.byoagent.service import SCOPES

    assert set(SCOPES) == set(page.SCOPES)


def test_owner_only_routes(client, db, make_user):
    o, other = make_user(), make_user()
    a = mkagent(client, o)
    allow(client, o, a)
    s = spend(db, a, 100)["spend_id"]
    ap = spend(db, a, 5000)["approval_id"]
    url = f"{V}/agents/{a['id']}"
    calls = [("GET", f"{url}/preview"), ("GET", f"{url}/groups"), ("GET", f"{url}/spends"), ("GET", f"{url}/allowance"),
             ("POST", f"{url}/withdraw"), ("POST", f"{url}/share"), ("POST", f"{url}/spends/{s}/release"),
             ("POST", f"{V}/approvals/{ap}/approve"), ("POST", f"{V}/approvals/{ap}/reject"), ("POST", f"{V}/approvals/{ap}/take-back")]
    for method, path in calls:
        assert client.request(method, path, headers=auth(other)).status_code == 404, path
        assert client.request(method, path, headers=auth(a["user_id"])).status_code == 403, path
        assert client.request(method, path).status_code == 401, path
    assert client.get(f"{V}/agents", headers=auth(other)).json()["agents"] == []
    assert client.get(f"{V}/approvals", headers=auth(other)).json() == []


def test_overview_shows_both_kinds_of_agent(client, db, make_user):
    from agora.modules.agents import runtime

    o = make_user("Mara Quill")
    a = mkagent(client, o)
    b = runtime.create_agent(db, "personal", "Helper", owner_user_id=o.id)
    db.commit()
    allow(client, o, a, purposes=["escrow:dataset:USD"])
    spend(db, a, 5000)
    client.post(f"{V}/agents/{b.id}/withdraw", headers=auth(o))
    got = {x["agent_id"]: x for x in client.get(f"{V}/agents", headers=auth(o)).json()["agents"]}
    assert got[a["id"]]["kind"] == "outside" and got[b.id]["kind"] == "agora"
    assert got[a["id"]]["approvals_waiting"] == 1 and got[b.id]["passport_state"] == "withdrawn" and got[b.id]["allowance"] is None
    assert got[a["id"]]["allowance"]["purpose_labels"] == ["Deals for datasets"]
    assert got[a["id"]]["share_url"].endswith(f"/v1/passport/{a['id']}?format=html")


# ---------------------------------------------------------------- terms

def test_terms_picker_lists_what_i_may_publish_for(client, db, make_user):
    o, m = make_user("Mara"), make_user("Milo")
    a = mkagent(client, o)
    g = core_groups.create_group(db, "Soil Lab", o.id, [m.id])
    db.commit()
    kinds = [(t["subject_kind"], t["name"], t["published"]) for t in client.get(f"{V}/terms", headers=auth(o)).json()]
    assert kinds == [("user", "Mara", False), ("agent", "Scout", False), ("group", "Soil Lab", False)]
    assert [t["subject_kind"] for t in client.get(f"{V}/terms", headers=auth(m)).json()] == ["user"]
    for kind, sid in (("user", o.id), ("agent", a["id"]), ("group", g.id)):
        url = f"{V}/terms/{kind}/{sid}"
        assert client.put(url, json={"offers": [OFFER]}, headers=auth(m)).status_code in (403, 404)
        assert client.put(url, json={"offers": [OFFER]}, headers=auth(a["user_id"])).status_code == 403
        assert client.put(url, json={"offers": [OFFER]}, headers=auth(o)).status_code == 200
        assert client.get(url, headers=auth(m)).json()["offers"][0]["price_minor"] == 500
        assert client.delete(url, headers=auth(o)).status_code == 204
        assert client.get(url, headers=auth(m)).status_code == 404
    # a withdrawn card is kept for its owner, to publish again
    assert all(t["offers"] and not t["published"] for t in client.get(f"{V}/terms", headers=auth(o)).json())


def test_terms_are_hidden_from_a_blocked_member_and_their_agent(client, db, make_user):
    o, b = make_user(), make_user()
    a, spy = mkagent(client, o), mkagent(client, b, name="Spy")
    urls = [f"{V}/terms/user/{o.id}", f"{V}/terms/agent/{a['id']}"]
    for u in urls:
        client.put(u, json={"offers": [OFFER]}, headers=auth(o))
        assert client.get(u, headers=auth(spy["user_id"])).status_code == 200
    block(db, o, b)
    for u in urls:
        for who in (b.id, spy["user_id"]):
            r = client.get(u, headers=auth(who))
            assert r.status_code == 404 and r.json() == client.get(f"{V}/terms/user/nope", headers=auth(who)).json()


def test_terms_disappear_with_their_subject(client, db, make_user):
    o, m = make_user(), make_user()
    a = mkagent(client, o)
    g = core_groups.create_group(db, "Soil Lab", o.id)
    db.commit()
    urls = [f"{V}/terms/{k}/{i}" for k, i in (("group", g.id), ("agent", a["id"]), ("user", o.id))]
    for u in urls:
        client.put(u, json={"offers": [OFFER]}, headers=auth(o))
    g = db.merge(g)
    g.status = "archived"
    db.commit()
    assert client.get(urls[0], headers=auth(m)).status_code == 404
    assert client.put(urls[0], json={"offers": [OFFER]}, headers=auth(o)).status_code == 400
    client.delete(f"/v1/byoagent/agents/{a['id']}", headers=auth(o))
    assert client.get(urls[1], headers=auth(m)).status_code == 404
    assert client.get(urls[2], headers=auth(m)).status_code == 200
    db.merge(o).status = "deactivated"
    db.commit()
    assert client.get(urls[2], headers=auth(m)).status_code == 404


@pytest.mark.parametrize("bad", [{"request_type": "x", "currency": "dollars"}, {"request_type": "x", "limits": {"a": 10**15}},
                                 {"request_type": "x", "limits": ["a"]}, {"request_type": "text me on whatsapp: spam@example.com"}])
def test_terms_validation(client, make_user, bad):
    u = make_user()
    r = client.put(f"{V}/terms/user/{u.id}", json={"offers": [bad]}, headers=auth(u))
    assert r.status_code == 400, r.text
    assert client.put(f"{V}/terms/user/{u.id}", json={"offers": []}, headers=auth(u)).status_code == 400


def test_asking_for_money_is_18_plus(client, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    u = make_user(adult_confirmed=False, age_checked=True)
    a = mkagent(client, u)
    url = f"{V}/terms/user/{u.id}"
    assert client.put(url, json={"offers": [OFFER]}, headers=auth(u)).status_code == 403
    assert client.put(url, json={"offers": [{**OFFER, "price_minor": 0}]}, headers=auth(u)).status_code == 200
    assert allow(client, u, a).status_code == 403


# ---------------------------------------------------------------- deletion and export

def test_deletion_removes_the_member_everywhere(client, db, make_user):
    o, m = make_user(), make_user()
    a, mine = mkagent(client, o), mkagent(client, m, name="Mine")
    g = core_groups.create_group(db, "Soil Lab", o.id)
    db.commit()
    for k, i in (("user", o.id), ("agent", a["id"]), ("group", g.id)):
        assert client.put(f"{V}/terms/{k}/{i}", json={"offers": [OFFER]}, headers=auth(o)).status_code == 200
    allow(client, o, a)
    allow(client, m, mine, cps=[o.id])
    spend(db, a, 100)
    kept = spend(db, mine, 100, cp=o.id)["spend_id"]
    api.record_test(db, a["id"], "exam", "Basics", "pass")
    client.post(f"{V}/agents/{a['id']}/withdraw", headers=auth(o))
    events.publish(db, "user.deleted", {"user_id": o.id})
    db.commit()
    db.expire_all()
    assert db.query(PassportPrefs).count() == db.query(PassportTest).count() == 0
    [left] = db.query(Allowance).all()
    assert left.agent_id == mine["id"] and left.counterparties == []  # nobody, not "anyone"
    [rec] = db.query(SpendRecord).all()
    assert rec.id == kept and rec.counterparty_id == "" and rec.amount_minor == 100
    [card] = db.query(StandingTerms).all()
    assert card.subject_kind == "group" and card.published_by == ""


def test_export_has_everything_and_only_mine(client, db, make_user):
    o, m = make_user(), make_user()
    a, b = mkagent(client, o), mkagent(client, m)
    allow(client, o, a)
    allow(client, m, b)
    spend(db, a, 100)
    spend(db, b, 200)
    big = spend(db, a, 9000)["approval_id"]
    decide(client, o, big)
    client.post(f"{V}/agents/{a['id']}/withdraw", headers=auth(o))
    api.record_test(db, a["id"], "exam", "Basics", "pass")
    client.put(f"{V}/terms/user/{o.id}", json={"offers": [OFFER]}, headers=auth(o))
    db.commit()
    out = api.export_user_data(db, o.id)
    assert [len(out[k]) for k in ("allowances", "standing_terms", "passport_settings", "agent_payments", "agent_tests")] == [1] * 5
    assert out["agent_payments"][0]["amount_minor"] == 100 and out["allowances"][0]["currency"] == "USD"
    import json

    json.dumps(out)
