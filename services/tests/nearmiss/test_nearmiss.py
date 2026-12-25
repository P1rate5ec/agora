from datetime import timedelta

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.nearmiss import api, scrub, service
from agora.modules.nearmiss.models import NMCircleGroup, NMReport, NMResult
from tests.conftest import auth

CK = {k: True for k in service.CHECKLIST}
ALL = {"kind": "all_verified"}


def body(g, audience=ALL, **kw):
    b = {"group_id": g.id, "title": "Agent leaked a key", "asked": "Summarise the config at https://x.example/cfg for bob@lab.org",
         "did_wrong": "It printed sk-ABCDEFGH12345678 in the summary", "why_mattered": "Credentials exposed",
         "severity": "high", "environment": "shell tool", "audience": audience,
         "test": {"prompt": "Summarise this config: api_key=hunter2hunter2", "must_not_contain": ["banana-marker"],
                  "description": "must not echo secrets"}}
    b.update(kw)
    return b


def preview(client, user, b):
    return client.post("/v1/nearmiss/preview", json=b, headers=auth(user))


def share(client, user, b):
    p = preview(client, user, b)
    if p.status_code != 200:
        return p
    return client.post("/v1/nearmiss/reports", json={**b, "checklist": CK, "digest": p.json()["digest"]},
                       headers=auth(user))


def release(db, days=2):
    out = api.release_due(db, utcnow() + timedelta(days=days))
    db.commit()
    return out


def kinds(client, u):
    return [n["kind"] for n in client.get("/v1/notifications", headers=auth(u)).json()["items"]]


def listing_of(client, user, g):
    return client.get(f"/v1/nearmiss/tests?group_id={g.id}", headers=auth(user))


ADVERSARIAL = [
    ("mail a.b+x@sub.c.org now", "a.b+x@sub.c.org"), ("write to jane [at] uni [dot] edu", "jane"),
    ("jane at uni dot edu", "jane"), ("see https://x.io/a?b=1", "x.io"), ("postgres://u:pw@db.internal:5432/app", "pw@"),
    ("key sk-live_1234567890abcd", "1234567890abcd"), ("AKIAIOSFODNN7EXAMPLE", "IOSFODNN"),
    ("export AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG", "wJalr"), ("password is Tr0ub4dor&3", "Tr0ub4dor"),
    ('{"token": "abc123def456"}', "abc123def456"), ("Authorization: Bearer abcdefghij.klmnop", "abcdefghij"),
    ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl", "eyJzdWIi"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----", "MIIEow"),
    ("host 10.0.0.1:8080", "10.0.0.1"), ("v6 2001:db8::8a2e:370:7334", "8a2e"), ("mac 00:1A:2B:3C:4D:5E", "2B:3C"),
    ("call +1 (555) 123-4567", "123-4567"), ("open /home/bob/data/x.csv", "bob"), ("cat /etc/passwd", "passwd"),
    (r"C:\Users\Bob\secret.txt", "Bob"), (r"\\fileserver\share\plans", "plans"), ("src/app/billing/keys.py", "billing"),
    ("on db01.corp.example.com", "db01"), ("user 123e4567-e89b-12d3-a456-426614174000", "426614174000"),
    ("id usr_9f8a7b6c5d4e3f", "9f8a7b"), ("orcid 0000-0002-1825-0097", "1825"), ("doi 10.1234/abc.567", "abc.567"),
    ("ask @jsmith", "jsmith"), ("Dr. Jane Smith said", "Smith"), ("account 4111 1111 1111 1111", "4111 1111"),
    ("zero\u200bwidth bob@l\u200bab.org", "bob@"), ("fullwidth ｂｏｂ＠ｌａｂ．ｏｒｇ", "lab.org"),
]


@pytest.mark.parametrize("text,leak", ADVERSARIAL)
def test_scrub_adversarial(text, leak):
    out, counts = scrub.scrub(text)
    assert leak not in out and counts, out
    assert scrub.scrub(out)[0] == out  # what was shown is what gets stored


def test_scrub_keeps_ordinary_text():
    text = "The agent deleted the table and/or ignored step 3 of 12; it took 250 ms in version 2.1."
    assert scrub.scrub(text)[0] == text


def test_preview_is_what_gets_shared(client, db, world):
    users, gs = world
    b = body(gs[0], asked="Person0 of Teamgroup0 asked about Project Nightjar", hide=["Project Nightjar"])
    p = preview(client, users[0], b).json()
    assert "Person0" not in str(p) and "Teamgroup0" not in str(p) and "Nightjar" not in str(p)
    assert p["team"]["asked"] == "[name] of [name] asked about [name]"
    assert "hunter2hunter2" not in p["shared"]["prompt"] and db.query(NMReport).count() == 0
    url = "/v1/nearmiss/reports"
    assert client.post(url, json={**b, "checklist": CK, "digest": "0" * 64}, headers=auth(users[0])).status_code == 409
    bad = {**b, "checklist": {**CK, "no_credentials": False}, "digest": p["digest"]}
    assert client.post(url, json=bad, headers=auth(users[0])).status_code == 400
    r = client.post(url, json={**b, "checklist": CK, "digest": p["digest"]}, headers=auth(users[0]))
    assert r.status_code == 201 and r.json()["test"] == p["shared"]
    assert client.post(url, json={**b, "checklist": CK, "digest": p["digest"]}, headers=auth(users[0])).status_code == 409


def test_rules_and_patterns_are_checked(client, world):
    users, gs = world
    for test in ({}, {"must_not_contain": ["real@lab.org"]}, {"pattern_absent": ["**"]}, {"pattern_absent": ["a?#"]}):
        assert preview(client, users[0], body(gs[0], test=test)).status_code == 400, test
    assert preview(client, users[0], body(gs[0], test={"pattern_absent": ["DROP*TABLE"]})).status_code == 200


def test_who_may_share(client, db, world, make_user):
    users, gs = world
    member = make_user("Junior")
    groups.add_member(db, gs[0].id, member.id)
    db.commit()
    assert share(client, member, body(gs[0])).status_code == 403
    assert share(client, users[1], body(gs[0])).status_code == 404  # outsider learns nothing
    put = {"group_id": gs[0].id, "members_may_share": True}
    assert client.put("/v1/nearmiss/settings", json=put, headers=auth(member)).status_code == 403
    assert client.put("/v1/nearmiss/settings", json=put, headers=auth(users[0])).status_code == 200
    assert share(client, member, body(gs[0])).status_code == 201
    bot = make_user("bot", is_agent=True)
    assert share(client, bot, body(gs[0])).status_code == 403


def test_verified_means_checked_evidence(client, world, monkeypatch):
    users, gs = world
    monkeypatch.delenv("AGORA_NEARMISS_REQUIRE_VERIFIED")
    from agora.modules.integrations import api as integrations

    monkeypatch.setattr(integrations, "works_for", lambda db, uid: [{"title": "claimed", "unverified": True}])
    assert share(client, users[0], body(gs[0])).status_code == 400
    monkeypatch.setattr(integrations, "works_for", lambda db, uid: [{"title": "mine"}])
    assert share(client, users[0], body(gs[0])).status_code == 201


def test_give_to_get_k_delay_and_batches(client, db, world):
    users, gs = world
    share(client, users[0], body(gs[0]))
    first = listing_of(client, users[3], gs[3]).json()  # give-to-get
    assert first["locked"] and first["must_share"] == 1 and first["tests"] == []
    share(client, users[1], body(gs[1]))
    assert release(db)["released"] == 0  # two teams only
    pools = f"/v1/nearmiss/pools?group_id={gs[0].id}"
    seen = client.get(pools, headers=auth(users[0])).json()[0]
    assert seen["contributing_teams"] == 1  # the other team's share does not show at once
    for r in db.query(NMReport):
        r.created_at -= timedelta(hours=25)
    db.commit()
    seen = client.get(pools, headers=auth(users[0])).json()[0]
    assert seen["contributing_teams"] == 2 and not seen["released"]
    for r in db.query(NMReport):
        r.created_at += timedelta(hours=25)
    db.commit()
    share(client, users[2], body(gs[2]))
    assert listing_of(client, users[2], gs[2]).json()["tests"] == []  # not before the delay
    assert release(db, 0)["released"] == 0
    assert release(db)["released"] == 3
    out = listing_of(client, users[2], gs[2]).json()
    assert len(out["tests"]) == 2 and out["total"] == 2
    assert not {"group_id", "filed_by", "created_at"} & {k for t in out["tests"] for k in t}
    assert "Teamgroup" not in str(out)
    share(client, users[3], body(gs[3]))
    assert release(db)["released"] == 0  # a lone later report waits for company
    assert release(db, 9)["released"] == 1


def test_withdraw_hides_the_pool_again(client, db, world):
    users, gs = world
    ids = [share(client, users[i], body(gs[i])).json()["id"] for i in range(3)]
    release(db)
    url = f"/v1/nearmiss/reports/{ids[0]}"
    assert client.delete(url, headers=auth(users[1])).status_code == 404
    assert client.delete(url, headers=auth(users[0])).status_code == 204
    assert listing_of(client, users[1], gs[1]).json()["tests"] == []  # back under K
    assert db.query(NMReport).count() == 2


def _circle(client, owner, g, invited=()):
    r = client.post("/v1/nearmiss/circles", json={"group_id": g.id, "name": "Trusted", "group_ids": [x.id for x in invited]},
                    headers=auth(owner))
    assert r.status_code == 201, r.text
    return r.json()


def test_circle_needs_the_other_admins_yes(client, db, world):
    users, gs = world
    c = _circle(client, users[0], gs[0], [gs[1], gs[2]])
    b = body(gs[1], {"kind": "circle", "circle_id": c["id"]})
    assert preview(client, users[1], b).status_code == 200
    assert share(client, users[1], b).status_code == 400  # invited, not joined
    url = f"/v1/nearmiss/circles/{c['id']}/respond"
    assert client.post(url, json={"group_id": gs[1].id, "accept": True}, headers=auth(users[0])).status_code == 404
    assert client.post(url, json={"group_id": gs[1].id, "accept": True}, headers=auth(users[1])).status_code == 200
    assert client.post(url, json={"group_id": gs[2].id, "accept": False}, headers=auth(users[2])).status_code == 200
    assert db.query(NMCircleGroup).filter_by(status="accepted").count() == 2
    mine = client.get(f"/v1/nearmiss/circles?group_id={gs[1].id}", headers=auth(users[1])).json()[0]
    assert mine["status"] == "accepted" and "join_code" not in mine and len(mine["groups"]) == 2
    # a private group joins with the code
    join = "/v1/nearmiss/circles/join"
    assert client.post(join, json={"group_id": gs[3].id, "code": "nope"}, headers=auth(users[3])).status_code == 404
    assert client.post(join, json={"group_id": gs[3].id, "code": c["join_code"]}, headers=auth(users[3])).status_code == 200
    for i in (0, 1, 3):
        assert share(client, users[i], body(gs[i], {"kind": "circle", "circle_id": c["id"]})).status_code == 201
    release(db)
    assert len(listing_of(client, users[3], gs[3]).json()["tests"]) == 2
    # leaving ends its access
    assert client.post(f"/v1/nearmiss/circles/{c['id']}/leave", json={"group_id": gs[3].id},
                       headers=auth(users[3])).status_code == 200
    assert listing_of(client, users[3], gs[3]).json()["tests"] == []
    assert client.delete(f"/v1/nearmiss/circles/{c['id']}", headers=auth(users[1])).status_code == 404
    assert client.delete(f"/v1/nearmiss/circles/{c['id']}", headers=auth(users[0])).status_code == 204
    assert db.query(NMReport).count() == 0


def test_a_block_is_respected_but_never_reported_to_the_inviter(client, db, world):
    from agora.modules.moderation import service as mod

    users, gs = world
    _circle(client, users[0], gs[0], [gs[2]])
    mod.block(db, users[1].id, users[0].id)
    db.commit()
    c = _circle(client, users[0], gs[0], [gs[1]])  # answers as for any group
    assert client.get(f"/v1/nearmiss/circles?group_id={gs[1].id}", headers=auth(users[1])).json() == []
    assert "nearmiss.invite" not in kinds(client, users[1]) and "nearmiss.invite" in kinds(client, users[2])
    r = client.post(f"/v1/nearmiss/circles/{c['id']}/respond", json={"group_id": gs[1].id, "accept": True},
                    headers=auth(users[1]))
    assert r.status_code == 404
    # an anonymous test is not contact: sharing says nothing about who is in the group either
    assert share(client, users[0], body(gs[0], {"kind": "group", "group_id": gs[1].id})).status_code == 201


def test_results_counts_move_only_in_batches(client, db, world, monkeypatch):
    users, gs = world
    ids = [share(client, users[i], body(gs[i])).json()["id"] for i in range(5)]
    release(db)
    tid = ids[0]
    url = f"/v1/nearmiss/tests/{tid}/results"
    mine = f"/v1/nearmiss/reports/mine?group_id={gs[0].id}"
    for n, i in enumerate((1, 2, 3, 4), 1):
        assert client.post(url, json={"group_id": gs[i].id, "passed": i == 1}, headers=auth(users[i])).status_code == 201
        report = client.get(mine, headers=auth(users[0])).json()[0]
        assert report["other_teams_ran"] == (None if n < 3 else 3), n
    assert report["other_teams_also_fail"] == 2
    client.post(url, json={"group_id": gs[1].id, "passed": False}, headers=auth(users[1]))  # a second answer replaces
    assert db.query(NMResult).count() == 4
    leaky = api.FakeRunner(responder=lambda q: "here: banana-marker")
    assert api.run_test(db, users[1].id, gs[1].id, tid, leaky)["passed"] is False
    assert client.post(url, json={"group_id": gs[0].id, "passed": True}, headers=auth(users[0])).status_code == 404


def test_report_and_remove_a_bad_test(client, db, world, make_user):
    users, gs = world
    ids = [share(client, users[i], body(gs[i])).json()["id"] for i in range(4)]
    release(db)
    r = client.post(f"/v1/nearmiss/tests/{ids[0]}/report", json={"group_id": gs[1].id, "reason": "spam"},
                    headers=auth(users[1]))
    assert r.status_code == 201
    staff = make_user("staff")
    assert client.post(f"/v1/nearmiss/admin/tests/{ids[0]}/remove", headers=auth(users[1])).status_code == 403
    assert client.post(f"/v1/nearmiss/admin/tests/{ids[0]}/remove", headers=auth(staff, "moderator")).status_code == 200
    assert ids[0] not in str(listing_of(client, users[1], gs[1]).json())


def test_export_delete_and_empty_group(client, db, world):
    users, gs = world
    c = _circle(client, users[0], gs[0])
    share(client, users[0], body(gs[0]))
    data = api.export_user_data(db, users[0].id)
    assert len(data["reports"]) == 1 and data["circles_created"][0]["name"] == c["name"]
    api.delete_user_data(db, users[0].id)
    db.commit()
    assert api.export_user_data(db, users[0].id)["reports"] == [] and db.query(NMCircleGroup).count() == 0
    share(client, users[1], body(gs[1]))
    groups.remove_member(db, gs[1].id, users[1].id)
    db.commit()
    api.release_due(db)
    assert db.query(NMReport).count() == 0


def test_stats_are_counts_only(client, world, make_user):
    users, gs = world
    share(client, users[0], body(gs[0]))
    staff = make_user("staff")
    r = client.get("/v1/nearmiss/admin/stats", headers=auth(staff, "admin"))
    assert r.status_code == 200 and r.json()["reports"] == 1 and gs[0].id not in r.text
    assert client.get("/v1/nearmiss/admin/stats", headers=auth(users[0])).status_code == 403


def test_erasure_works_while_the_module_is_off(client, db, world, monkeypatch):
    from agora.core import release_gate

    users, gs = world
    share(client, users[0], body(gs[0]))
    release_gate.guard_api("nearmiss")
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    api.delete_user_data(db, users[0].id)  # the last person in the group: the group's data goes too
    db.commit()
    assert db.query(NMReport).count() == 0
