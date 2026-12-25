"""One test per rule: parameters, one vote at a time, adoption races, objections, exits, preview, privacy."""
import hashlib
from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError

import agora.modules.rulebooks.handlers  # noqa: F401
from agora.core.errors import Conflict
from agora.core.groups import add_member, create_group, remove_member
from agora.core.models import User
from agora.modules.ipregistry import api as ip_api
from agora.modules.ledger import api as ledger_api
from agora.modules.ledger.contributions import KINDS as LEDGER_KINDS
from agora.modules.rulebooks import api, owners, service, votes
from agora.modules.rulebooks.models import Rulebook
from tests.conftest import auth

H = hashlib.sha256(b"thing").hexdigest()


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_RULEBOOKS", "1")


@pytest.fixture
def lab(db, make_user):
    a, b, c = make_user("Ada"), make_user("Ben"), make_user("Cy")
    g = create_group(db, "Lab", a.id, [b.id, c.id])
    db.commit()
    return g, a, b, c


def propose(client, g, user, template="equal", params=None):
    return client.post(f"/v1/rulebooks/groups/{g.id}/propose", json={"template": template, "params": params or {}},
                       headers=auth(user))


def vote(client, rb, user, choice="yes"):
    return client.post(f"/v1/governance/proposals/{rb['proposal_id']}/vote", json={"choice": choice}, headers=auth(user))


def adopt(client, g, users, template="equal", params=None):
    r = propose(client, g, users[0], template, params)
    assert r.status_code == 200, r.text
    for u in users:
        assert vote(client, r.json(), u).status_code == 201
    return r.json()


def view(client, g, user):
    return client.get(f"/v1/rulebooks/groups/{g.id}", headers=auth(user)).json()


def title(client, db, g, by, **kw):
    t = ip_api.create_title(db, by.id, "code", "Parser", H, group_id=g.id, **kw)
    db.commit()
    return t


def obj(client, t, user, reason="I did more"):
    return client.post(f"/v1/rulebooks/titles/{t['id']}/object", json={"reason": reason}, headers=auth(user))


@pytest.mark.parametrize("template,params", [
    ("equal", {"objection_days": 0}), ("equal", {"objection_days": 91}), ("equal", {"objection_days": None}),
    ("equal", {"objection_days": 3.5}), ("equal", {"objection_days": True}), ("equal", {"exit_rule": "burn"}),
    ("equal", {"surprise": 1}), ("equal", {"kind_weights": {"code": 2}}), ("equal", {"notice": ["x"]}),
    ("by_contribution", {"kind_weights": [1]}), ("by_contribution", {"kind_weights": {"juggling": 1}}),
    ("by_contribution", {"kind_weights": {"code": -1}}), ("by_contribution", {"kind_weights": {"code": 101}}),
    ("by_contribution", {"kind_weights": {k: 0 for k in LEDGER_KINDS}}),
    ("funder_first", {"funder_name": "F", "funder_bps": True}), ("funder_first", {"funder_name": "F", "funder_bps": 0}),
    ("funder_first", {"funder_bps": 10}), ("lab_owned", {"lab_name": "   "}),
])
def test_bad_settings_are_refused_at_proposal_time(client, lab, template, params):
    g, a, *_ = lab
    assert propose(client, g, a, template, params).status_code == 422
    assert view(client, g, a)["history"] == []


def test_kinds_match_the_ledger():
    assert list(service.KINDS) == list(LEDGER_KINDS)


@pytest.mark.parametrize("n", [1, 3, 7, 11, 13])
def test_shares_always_add_to_ten_thousand(n):
    s = service.split_bps({f"u{i}": i + 1 for i in range(n)}, 10000 - 3333)
    assert sum(s.values()) == 6667


def test_one_vote_at_a_time_and_withdraw(client, db, lab):
    g, a, b, c = lab
    first = propose(client, g, b).json()
    assert propose(client, g, a).status_code == 409
    url = f"/v1/rulebooks/groups/{g.id}/rulebooks/{first['id']}/withdraw"
    assert client.post(url, headers=auth(c)).status_code == 403  # not the proposer, not an admin
    assert [view(client, g, u)["pending"]["can_withdraw"] for u in (a, b, c)] == [True, True, False]
    assert client.post(url, headers=auth(b)).json()["status"] == "withdrawn"
    assert client.post(url, headers=auth(b)).status_code == 409
    for u in (a, b, c):  # the old governance vote can still close, but adopts nothing
        vote(client, first, u)
    assert api.active_rulebook(db, g.id) is None
    assert propose(client, g, a).status_code == 200


def test_failed_vote_is_marked_and_frees_the_slot(client, db, lab):
    g, a, b, c = lab
    rb = propose(client, g, a).json()
    for u in (a, b, c):
        vote(client, rb, u, "no")
    out = view(client, g, a)
    assert out["pending"] is None and out["history"][0]["status"] == "rejected"
    assert propose(client, g, a).status_code == 200


def test_a_hand_made_governance_vote_cannot_adopt(client, db, lab):
    g, a, b, c = lab
    rb = propose(client, g, a).json()
    r = client.post(f"/v1/governance/groups/{g.id}/proposals", headers=auth(b),
                    json={"action": "rulebook_adopt", "title": "Order pizza?", "payload": {"rulebook_id": rb["id"]}})
    for u in (a, b, c):
        vote(client, {"proposal_id": r.json()["id"]}, u)
    assert api.active_rulebook(db, g.id) is None
    assert view(client, g, a)["pending"]["id"] == rb["id"]


def test_older_version_never_replaces_a_newer_one(client, db, lab):
    g, a, *_ = lab
    old = Rulebook(group_id=g.id, template="equal", params={}, version=1, status="proposed", proposed_by=a.id,
                   proposal_id="p-old")
    new = Rulebook(group_id=g.id, template="equal", params={}, version=2, status="active", proposed_by=a.id)
    db.add_all([old, new])
    db.commit()
    votes.on_vote_passed(db, {"id": "p-old", "group_id": g.id, "payload": {"rulebook_id": old.id}})
    assert old.status == "outdated" and api.active_rulebook(db, g.id)["version"] == 2


def test_database_allows_one_active_rulebook(db, lab):
    g, a, *_ = lab
    for v in (1, 2):
        db.add(Rulebook(group_id=g.id, template="equal", params={}, version=v, status="active", proposed_by=a.id))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_adopted_after_the_proposer_left_or_was_deleted(client, db, lab):
    g, a, b, c = lab
    rb = propose(client, g, b).json()
    remove_member(db, g.id, b.id)
    api.delete_user_data(db, b.id)
    db.commit()
    vote(client, rb, a)
    vote(client, rb, c)
    from agora.core.ids import utcnow
    from agora.modules.governance import api as gov_api

    gov_api.close_due_votes(db, utcnow() + timedelta(days=30))
    db.commit()
    assert api.active_rulebook(db, g.id)["id"] == rb["id"]
    assert view(client, g, a)["active"]["proposed_by_name"] == "(deleted account)"
    assert [o["user_id"] for o in api.default_owners(db, g.id)["owners"]] == sorted([a.id, c.id])


def test_archived_group_cannot_adopt(client, db, lab):
    g, a, b, c = lab
    rb = propose(client, g, a).json()
    g.status = "archived"
    db.commit()
    for u in (a, b, c):
        vote(client, rb, u)
    assert api.active_rulebook(db, g.id) is None
    assert view(client, g, a)["history"][0]["status"] == "not_applied"


def test_agents_and_deleted_accounts_never_own(client, db, lab, make_user, monkeypatch):
    g, a, b, c = lab
    g.ai_policy = "post"
    bot = make_user("Bot", is_agent=True, owner_user_id=b.id)
    stray = make_user("Stray", is_agent=True)
    gone = make_user("Gone", status="deleted")
    add_member(db, g.id, bot.id)
    add_member(db, g.id, stray.id)
    db.commit()
    adopt(client, g, [a, b, c], "by_contribution")
    monkeypatch.setattr(ledger_api, "contributions_for", lambda *_: [
        {"group_id": g.id, "user_id": u.id, "kind": "code", "status": "confirmed"} for u in (bot, stray, gone, a)])
    d = api.default_owners(db, g.id, "p")
    assert {o["user_id"]: o["share_bps"] for o in d["owners"]} == {a.id: 5000, b.id: 5000}
    assert d["owners"] and db.get(User, stray.id).is_agent


def test_zero_weight_work_falls_back_to_equal(client, db, lab, monkeypatch):
    g, a, b, c = lab
    adopt(client, g, [a, b, c], "by_contribution", {"kind_weights": {"review": 0}})
    monkeypatch.setattr(ledger_api, "contributions_for",
                        lambda *_: [{"group_id": g.id, "user_id": a.id, "kind": "review", "status": "confirmed"}])
    d = api.default_owners(db, g.id, "p")
    assert sum(o["share_bps"] for o in d["owners"]) == 10000 and len(d["owners"]) == 3


def test_disputed_entries_are_left_out_and_said_so(client, db, lab, monkeypatch):
    g, a, b, c = lab
    adopt(client, g, [a, b, c], "by_contribution")
    monkeypatch.setattr(ledger_api, "contributions_for", lambda *_: [
        {"group_id": g.id, "user_id": a.id, "kind": "code", "status": "confirmed"},
        {"group_id": g.id, "user_id": b.id, "kind": "code", "status": "disputed"}])
    d = api.default_owners(db, g.id, "p")
    assert [o["user_id"] for o in d["owners"]] == [a.id]
    assert "disputed work in the contribution ledger that was not counted: 1" in d["notes"]


def test_a_ledger_failure_is_not_turned_into_equal_shares(client, db, lab, monkeypatch):
    g, a, b, c = lab
    adopt(client, g, [a, b, c], "by_contribution")

    def boom(*_):
        raise RuntimeError("db broke")

    monkeypatch.setattr(ledger_api, "contributions_for", boom)
    with pytest.raises(RuntimeError):
        api.default_owners(db, g.id, "p")


def test_funder_taking_everything_still_names_the_workers(client, db, lab, monkeypatch):
    g, a, b, c = lab
    adopt(client, g, [a, b, c], "funder_first", {"funder_name": "Fund", "funder_bps": 10000})
    d = api.default_owners(db, g.id)
    assert [o["share_bps"] for o in d["owners"]] == [10000] and d["contributor_ids"] == sorted([a.id, b.id, c.id])


@pytest.mark.parametrize("rule,counted", [("keep_existing", True), ("existing_only", False)])
def test_exit_rule_applies_and_rejoining_lifts_it(client, db, lab, monkeypatch, rule, counted):
    g, a, b, c = lab
    adopt(client, g, [a, b, c], "by_contribution", {"exit_rule": rule})
    monkeypatch.setattr(ledger_api, "contributions_for", lambda *_: [
        {"group_id": g.id, "user_id": u.id, "kind": "code", "status": "confirmed"} for u in (a, b)])
    remove_member(db, g.id, b.id)
    db.commit()
    assert (b.id in [o["user_id"] for o in api.default_owners(db, g.id, "p")["owners"]]) is counted
    add_member(db, g.id, b.id)
    db.commit()
    assert b.id in [o["user_id"] for o in api.default_owners(db, g.id, "p")["owners"]]
    assert owners.excluded_ids(db, g.id) == set()


def test_objection_window_edges(client, db, lab, monkeypatch):
    g, a, b, c = lab
    adopt(client, g, [a, b, c], "equal", {"objection_days": 1})
    t = title(client, db, g, a)
    from datetime import datetime

    from agora.modules.rulebooks import router as rb_router

    until = datetime.fromisoformat(t["rulebook"]["objection_until"])
    monkeypatch.setattr(rb_router, "utcnow", lambda: until + timedelta(microseconds=1))
    assert obj(client, t, b).status_code == 409
    monkeypatch.setattr(rb_router, "utcnow", lambda: until)
    assert obj(client, t, b).status_code == 200


def test_objections_duplicate_second_member_and_withdraw(client, db, lab):
    g, a, b, c = lab
    adopt(client, g, [a, b, c])
    t = title(client, db, g, a)
    first = obj(client, t, b).json()
    assert first["dispute_opened"] and first["status"] == "disputed"
    assert obj(client, t, b).status_code == 409
    second = obj(client, t, c, "Me too").json()
    assert not second["dispute_opened"] and second["dispute_id"] == first["dispute_id"]
    url = f"/v1/rulebooks/titles/{t['id']}/object"
    assert client.delete(url, headers=auth(b)).status_code == 200
    assert client.delete(url, headers=auth(b)).status_code == 404
    assert obj(client, t, b, "Again").status_code == 200
    assert len(api.export_user_data(db, b.id)["objections"]) == 1


def test_objecting_when_you_are_the_only_party_is_still_recorded(client, db, lab):
    g, a, b, c = lab
    adopt(client, g, [a, b, c], "lab_owned", {"lab_name": "Lab"})
    t = title(client, db, g, a)
    r = obj(client, t, a)
    assert r.status_code == 200 and r.json()["dispute_opened"] is False
    row = client.get(f"/v1/rulebooks/groups/{g.id}/titles", headers=auth(a)).json()["items"][0]
    assert row["my_objection"] and row["status"] == "asserted"


def test_objection_access(client, db, lab, make_user):
    g, a, b, c = lab
    adopt(client, g, [a, b, c])
    t = title(client, db, g, a)
    missing = client.post("/v1/rulebooks/titles/nope/object", json={"reason": "x"}, headers=auth(b))
    outsider = obj(client, t, make_user())
    assert missing.status_code == outsider.status_code == 404 and missing.json() == outsider.json()
    remove_member(db, g.id, b.id)
    db.commit()
    assert obj(client, t, b).status_code == 404
    agent = make_user(is_agent=True, owner_user_id=a.id)
    assert obj(client, t, agent).status_code == 403
    assert propose(client, g, agent).status_code == 403


def test_titles_list_shows_names_and_hides_blocked(client, db, lab):
    g, a, b, c = lab
    adopt(client, g, [a, b, c])
    title(client, db, g, a)
    from agora.modules.moderation import service as mod

    mod.block(db, a.id, b.id)
    db.commit()
    row = client.get(f"/v1/rulebooks/groups/{g.id}/titles", headers=auth(a)).json()["items"][0]
    assert sorted(o["name"] for o in row["owners"]) == ["A member", "Ada", "Cy"]
    assert row["window_open"] and row["awaiting_cosign"]


def test_preview_of_a_change_saves_nothing(client, db, lab):
    g, a, b, c = lab
    adopt(client, g, [a, b, c])
    r = client.post(f"/v1/rulebooks/groups/{g.id}/preview", headers=auth(b),
                    json={"template": "funder_first", "params": {"funder_name": "Fund", "funder_bps": 4000}}).json()
    assert [o["share_bps"] for o in r["current"]["owners"]] == [3334, 3333, 3333]
    assert r["proposed"]["owners"][0] == {"user_id": None, "name": "Fund", "share_bps": 4000,
                                          "basis": "rulebook: funder/employer first"}
    assert sum(o["share_bps"] for o in r["proposed"]["owners"]) == 10000
    assert {o["name"] for o in r["current"]["owners"]} == {"Ada", "Ben", "Cy"}
    assert len(view(client, g, a)["history"]) == 1


def test_acknowledgement_is_recorded_not_verified(client, db, lab, make_user):
    g, a, b, c = lab
    rb = adopt(client, g, [a, b, c])
    url = f"/v1/rulebooks/groups/{g.id}/rulebooks/{rb['id']}/acknowledgements"
    body = {"office": "Research office", "statement": "Received and noted.", "acknowledged_on": "2026-01-05"}
    assert client.post(url, json=body, headers=auth(b)).status_code == 403  # admins only
    assert client.post(url, json={**body, "acknowledged_on": "2999-01-01"}, headers=auth(a)).status_code == 400
    ack = client.post(url, json=body, headers=auth(a)).json()
    assert "not checked" in ack["label"]
    assert view(client, g, c)["active"]["acknowledgements"][0]["office"] == "Research office"
    assert client.get(f"/v1/rulebooks/groups/{g.id}", headers=auth(make_user())).status_code == 404
    api.delete_user_data(db, a.id)
    db.commit()
    assert view(client, g, b)["active"]["acknowledgements"][0]["added_by_name"] == "(deleted account)"
    assert client.delete(f"/v1/rulebooks/groups/{g.id}/acknowledgements/{ack['id']}", headers=auth(a)).status_code == 200


def test_propose_conflict_is_not_swallowed(db, lab):
    g, a, *_ = lab
    votes.propose(db, g.id, a.id, "equal", None)
    with pytest.raises(Conflict):
        votes.propose(db, g.id, a.id, "equal", None)


def test_adoption_notifies_members(client, db, lab):
    g, a, b, c = lab
    adopt(client, g, [a, b, c])
    r = client.get("/v1/notifications", headers=auth(b))
    assert "new rulebook" in r.text
    item = next(i for i in r.json()["items"] if i["kind"] == "rulebooks.adopted")
    assert item["data"]["link"] == f"/rulebooks?group={g.id}"  # not the empty "choose a group" screen
