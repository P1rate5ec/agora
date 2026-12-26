"""Missing Piece: who may be asked, what each side sees, the state machine, budgets, jobs and lifecycle."""
from datetime import timedelta

import pytest
from fastapi import HTTPException

from agora.core import events
from agora.core.ids import utcnow
from agora.core.models import EventLog
from agora.modules.missingpiece import api, contact, followup, service
from agora.modules.missingpiece.models import MPPing, MPRequest, Opportunity, TeamInvite
from agora.modules.moderation import safety
from agora.modules.moderation import service as moderation
from agora.modules.requests import api as requests_api
from tests.conftest import auth

BASE = "/v1/missingpiece"
SECRET = "zq9-unpublished-blocker"


@pytest.fixture
def people(db, make_user, monkeypatch):
    users = [make_user(f"P{i}") for i in range(4)]
    pool = {"ids": [u.id for u in users]}
    monkeypatch.setattr(service, "search_people", lambda _db, _t, exclude, limit, _v, basis="public": [
        {"user_id": u, "score": 0.5, "why": "Works with bayes"} for u in pool["ids"] if u not in exclude][:limit])
    return [*users, pool]


def asked(db, rid):
    return {p.user_id for p in db.query(MPPing).filter_by(request_id=rid)}


def post(client, user, **over):
    r = client.post(f"{BASE}/requests", json={"title": "Need help", "description": SECRET, **over}, headers=auth(user))
    assert r.status_code == 201, r.text
    return r.json()


def answer(client, user, rid, response="help", note="I can"):
    return client.post(f"{BASE}/requests/{rid}/respond", json={"response": response, "note": note}, headers=auth(user))


def notices(db, kind):
    db.expire_all()
    return [e.payload for e in db.query(EventLog).filter_by(type="notify") if e.payload["kind"] == kind]


@pytest.mark.parametrize("why", ["muted", "word", "contact", "restricted", "banned", "deactivated", "off", "agent", "never_checked"])
def test_nobody_is_asked_against_their_settings(db, people, why):
    author, target = people[0], people[1]
    if why == "muted":
        safety.mute(db, target.id, author.id)
    elif why == "word":
        safety.add_muted_word(db, target.id, "help")
    elif why == "contact":
        safety.set_contact_prefs(db, target.id, "groups", "filter")
    elif why == "restricted":
        safety.restrict(db, target.id, author.id)
    elif why in ("banned", "deactivated"):
        target.status = why
    elif why == "agent":
        target.is_agent = True
    elif why == "never_checked":
        target.adult_confirmed = False
    else:
        contact.set_pings_enabled(db, target.id, False)
    db.flush()
    req = service.create_request(db, author.id, "Need help")
    assert asked(db, req.id) == {people[2].id, people[3].id}
    helper = people[2]  # and nobody can get round it by a suggestion; one answer for every reason
    with pytest.raises(HTTPException) as e:
        service.refer(db, req.id, helper.id, target.id)
    assert (e.value.status_code, e.value.detail) == (400, service.CANNOT_ASK)


def test_only_the_cohort_is_asked_before_general_release(db, people, monkeypatch):
    monkeypatch.setenv("AGORA_FEATURE_MISSINGPIECE", "alpha")
    monkeypatch.setenv("AGORA_FEATURE_COHORT_MISSINGPIECE", people[1].id)
    assert asked(db, service.create_request(db, people[0].id, "Need help").id) == {people[1].id}


def test_why_and_offers_never_leak_a_hidden_field(client, db, make_user):
    author, helper = make_user("Author"), make_user("Helper")
    r = client.patch("/v1/profile/me", headers=auth(helper), json={
        # three words matching may read: fewer say too little to match anybody on (matching/textsim.MIN_WORDS)
        "methods": ["cryotomography"], "topics": ["ribosomes", "membranes"], "bio": "I do cryotomography of ribosomes",
        "visibility": {"methods": "matches", "topics": "public", "bio": "private"}})
    assert r.status_code == 200, r.text
    from agora.modules.matching import api as matching

    matching.refresh_fingerprint(db, helper.id)
    db.commit()
    req = post(client, author, title="cryotomography of ribosomes", description="", skills=["cryotomography"])
    assert asked(db, req["id"]) == {helper.id}
    assert answer(client, helper, req["id"]).status_code == 200
    row = client.get(f"{BASE}/requests/{req['id']}/helpers", headers=auth(author)).json()[0]
    assert "cryotomography" not in row["why"] and "score" not in row
    o = client.post(f"{BASE}/opportunities", json={"kind": "grant", "title": "cryotomography"}, headers=auth(author)).json()
    # typed text must not be able to test a hidden field: the hidden method finds nobody
    assert client.get(f"{BASE}/opportunities/{o['id']}/matches", headers=auth(author)).json() == []


def test_the_problem_stays_out_of_events_and_notices(client, db, people):
    post(client, people[0], title=SECRET)
    db.expire_all()
    assert not [e for e in db.query(EventLog) if SECRET in str(e.payload)]


def test_targeted_request_is_for_the_asked_only(client, db, people, make_user):
    author, asked_one, stranger = people[0], people[1], make_user("Stranger")
    rid = post(client, author)["id"]
    seen = client.get(f"{BASE}/requests/{rid}", headers=auth(asked_one)).json()
    assert seen["author_name"] == "P0" and seen["my_status"] == "pinged" and "waves" not in seen
    for r in (client.get(f"{BASE}/requests/{rid}", headers=auth(stranger)), answer(client, stranger, rid),
              client.post(f"{BASE}/requests/{rid}/refer", json={"user_id": people[2].id}, headers=auth(stranger)),
              client.get(f"{BASE}/requests/{rid}/helpers", headers=auth(asked_one)),
              client.get(f"{BASE}/requests/nope", headers=auth(stranger))):
        assert r.status_code == 404 and r.json()["detail"] == "request not found"
    answer(client, asked_one, rid)
    client.post(f"{BASE}/requests/{rid}/close", json={}, headers=auth(author))
    # once closed, people who did not offer to help no longer read it
    assert client.get(f"{BASE}/requests/{rid}", headers=auth(asked_one)).status_code == 200
    assert client.get(f"{BASE}/requests/{rid}", headers=auth(people[2])).status_code == 404
    assert client.get(f"{BASE}/inbox", headers=auth(people[2])).json() == []


def test_board_reader_can_offer_help_and_it_costs_no_budget(client, db, people, make_user):
    author, reader = people[0], make_user("Reader")
    rid = post(client, author, visibility="board")["id"]
    assert answer(client, reader, rid, "decline").status_code == 400
    assert answer(client, reader, rid).status_code == 200
    assert contact.pings_this_week(db, reader.id) == 0
    row = next(h for h in client.get(f"{BASE}/requests/{rid}/helpers", headers=auth(author)).json() if h["user_id"] == reader.id)
    assert row["display_name"] == "Reader" and row["source"] == "board"
    assert next(b for b in client.get(f"{BASE}/board", headers=auth(reader)).json())["my_status"] == "helping"
    assert answer(client, author, rid).status_code == 404  # not on one's own request


def test_the_author_is_told_once_per_helper(client, db, people):
    rid, helper = post(client, people[0])["id"], people[1]
    assert answer(client, helper, rid, "decline").status_code == 200
    for note in ("yes", "yes, tomorrow"):  # a change of mind is told; a double tap or a new note is not
        assert answer(client, helper, rid, note=note).status_code == 200
    assert len(notices(db, "missingpiece.helper")) == 1
    assert answer(client, helper, rid, "decline").json()["status"] == "withdrawn"
    assert answer(client, helper, rid).status_code == 409
    assert client.post(f"{BASE}/requests/{rid}/close", json={"helper_id": helper.id}, headers=auth(people[0])).status_code == 400


def test_block_or_ban_after_the_ask_ends_it(client, db, people):
    author, helper = people[0], people[1]
    rid = post(client, author)["id"]
    answer(client, helper, rid)
    moderation.block(db, helper.id, author.id)
    db.commit()
    assert client.get(f"{BASE}/requests/{rid}/helpers", headers=auth(author)).json() == []
    assert client.get(f"{BASE}/requests/{rid}/helpers/{helper.id}/connect", headers=auth(author)).status_code == 403
    assert client.get(f"{BASE}/inbox", headers=auth(helper)).json() == []
    author.status = "banned"
    db.commit()
    assert client.get(f"{BASE}/requests/{rid}", headers=auth(people[2])).status_code == 404
    assert answer(client, people[2], rid).status_code == 404


def test_one_tap_connect(client, db, people):
    author, helper = people[0], people[1]
    rid = post(client, author, title="T" * 300)["id"]
    url = f"{BASE}/requests/{rid}/helpers/{helper.id}/connect"
    assert client.post(url, json={}, headers=auth(author)).status_code == 400  # they did not offer
    answer(client, helper, rid)
    assert len(client.get(url, headers=auth(author)).json()["message"]) <= 600
    assert client.post(url, json={}, headers=auth(helper)).status_code == 404
    assert client.post(url, json={}, headers=auth(author)).status_code == 201
    assert requests_api.has_pending(db, author.id, helper.id)
    assert client.get(f"{BASE}/requests/{rid}/helpers", headers=auth(author)).json()[0]["connection"] == "pending"
    assert client.post(url, json={}, headers=auth(author)).status_code == 409


def test_a_filtered_connect_request_is_not_lost(client, db, people):
    author, helper = people[0], people[1]
    rid = post(client, author)["id"]
    answer(client, helper, rid)
    safety.set_contact_prefs(db, helper.id, "groups", "filter")
    db.commit()
    assert client.post(f"{BASE}/requests/{rid}/helpers/{helper.id}/connect", json={}, headers=auth(author)).status_code == 201
    assert [n["user_id"] for n in notices(db, "missingpiece.connect")] == [helper.id]


def test_close_asks_who_helped_and_whether_it_worked(client, db, people):
    author, helper = people[0], people[1]
    for title, outcome, status, credited in (("a", "solved", "resolved", 1), ("b", "not_solved", "closed", 0)):
        rid = post(client, author, title=title)["id"]
        answer(client, helper, rid)
        close = lambda body, rid=rid: client.post(f"{BASE}/requests/{rid}/close", json=body, headers=auth(author))
        assert close({"outcome": "great"}).status_code == 400
        body = close({"helper_id": helper.id, "outcome": outcome}).json()
        assert (body["status"], body["outcome"], body["helper_name"]) == (status, outcome, "P1")
        assert close({}).status_code == 409 and answer(client, helper, rid).status_code == 409
        n = [e for e in db.query(EventLog).filter_by(type="missingpiece.resolved") if e.payload["request_id"] == rid]
        assert len(n) == credited


def test_paid_offers_are_unavailable_until_the_deal_card_is(client, people, monkeypatch):
    author = people[0]
    monkeypatch.setenv("AGORA_FEATURE_ESCROW", "off")
    assert client.get(f"{BASE}/settings", headers=auth(author)).json()["paid_available"] is False
    r = client.post(f"{BASE}/requests", json={"title": "x", "offers": ["paid"]}, headers=auth(author))
    assert r.status_code == 400 and "not available yet" in r.json()["detail"]
    monkeypatch.setenv("AGORA_FEATURE_ESCROW", "ga")
    assert post(client, author, offers=["paid"])["offers"] == ["paid"]


def test_limits(client, db, people):
    author = people[0]
    post(client, author, title="Same")
    assert client.post(f"{BASE}/requests", json={"title": "same "}, headers=auth(author)).status_code == 409  # double submit
    for body in ({"title": "x" * 301}, {"title": "x", "skills": ["y" * 101]}, {"title": "x", "skills": ["y"] * 21}):
        assert client.post(f"{BASE}/requests", json=body, headers=auth(author)).status_code == 422
    codes = [client.post(f"{BASE}/requests", json={"title": f"t{i}"}, headers=auth(author)).status_code for i in range(6)]
    assert codes[-1] == 429
    assert client.get(f"{BASE}/board?limit=1000", headers=auth(author)).status_code == 422
    assert len(client.get(f"{BASE}/requests/mine?limit=2&offset=1", headers=auth(author)).json()) == 2


def test_weekly_budget_holds_over_requests_and_suggestions(db, people, make_user):
    target = people[1]
    for i in range(contact.WEEKLY_PING_CAP):
        service.create_request(db, people[0].id, f"r{i}")
    last = service.create_request(db, make_user("Another").id, "one more")
    assert asked(db, last.id) == {people[0].id}  # everyone else has had three asks this week
    r0 = db.query(MPRequest).filter_by(title="r0").one()
    new = make_user("New")
    assert service.refer(db, r0.id, target.id, new.id).source == "referral"
    assert db.query(MPPing).filter_by(request_id=r0.id, user_id=target.id).one().status == "referred"
    for _ in range(2):
        with pytest.raises(HTTPException):
            service.refer(db, r0.id, target.id, people[2].id)


def test_widening_skips_banned_authors_and_stops(db, people, make_user):
    author, pool = people[0], people[4]
    pool["ids"] = []
    req = service.create_request(db, author.id, "Need help")
    late, now = make_user("Late"), utcnow()
    pool["ids"] = [late.id]
    author.status = "banned"
    assert api.widen_due(db, now + timedelta(hours=80)) == 0 and asked(db, req.id) == set()
    author.status = "active"
    for i in range(2, 10):
        api.widen_due(db, now + timedelta(hours=80 * i))
    assert asked(db, req.id) == {late.id} and req.waves == followup.MAX_WAVES


def test_no_widening_once_someone_helps(db, people):
    req = service.create_request(db, people[0].id, "Need help", batch_size=1)
    service.respond(db, req.id, next(iter(asked(db, req.id))), "help")
    assert api.widen_due(db, utcnow() + timedelta(days=9)) == 0


def test_follow_up_nudges_once_then_expires(db, people):
    req = service.create_request(db, people[0].id, "Need help")
    week = utcnow() + timedelta(days=8)
    assert api.follow_up(db, week) == {"nudged": 1, "expired": 0}
    assert api.follow_up(db, week) == {"nudged": 0, "expired": 0}
    assert api.follow_up(db, week + timedelta(days=60)) == {"nudged": 0, "expired": 1}
    assert req.status == "expired"


def test_jobs_are_registered(db):
    from agora.jobs import all_jobs

    jobs = {j.name: j for j in all_jobs()}
    assert jobs["missingpiece.widen_due"].available and jobs["missingpiece.follow_up"].available


def test_metrics_are_counts_for_staff(client, db, people):
    author, helper = people[0], people[1]
    rid = post(client, author)["id"]
    answer(client, helper, rid)
    client.post(f"{BASE}/requests/{rid}/close", json={"helper_id": helper.id, "outcome": "solved"}, headers=auth(author))
    db.expire_all()
    row = db.get(MPRequest, rid)
    assert client.get(f"{BASE}/metrics", headers=auth(author)).status_code == 403
    m = client.get(f"{BASE}/metrics", headers=auth(author, "moderator")).json()
    assert m["resolved"] == 1 and m["said_yes"] == 1 and m["week_old"] == 0
    m = followup.metrics(db, row.created_at.replace(tzinfo=utcnow().tzinfo) + timedelta(days=8))
    assert m["week_old"] == m["offer_in_7_days"] == m["useful_in_7_days"] == 1
    assert all(isinstance(v, int) for v in m.values())


def test_group_is_named_only_when_it_may_be(client, db, people):
    author, reader = people[0], people[1]
    g = client.post("/v1/groups", json={"name": "Quiet lab"}, headers=auth(author)).json()
    rid = post(client, author, group_id=g["id"])["id"]
    assert client.get(f"{BASE}/requests/{rid}", headers=auth(author)).json()["group_name"] == "Quiet lab"
    seen = client.get(f"{BASE}/requests/{rid}", headers=auth(reader)).json()
    assert seen["group_name"] is None and "group_id" not in seen
    assert client.post(f"{BASE}/requests", json={"title": "x", "group_id": g["id"]}, headers=auth(reader)).status_code == 403


def test_erasure_leaves_no_trace_of_a_helper(db, people):
    author, helper, other = people[0], people[1], people[2]
    req = service.create_request(db, author.id, "Need help")
    service.respond(db, req.id, helper.id, "help")
    p = db.query(MPPing).filter_by(request_id=req.id, user_id=other.id).one()
    p.referred_by = helper.id
    db.add(TeamInvite(opportunity_id="o", group_id="g", inviter_id=helper.id, user_id=other.id))
    service.close_request(db, req.id, author.id, helper.id)
    assert api.export_user_data(db, helper.id)["suggestions_made"]
    events.publish(db, "user.deleted", {"user_id": helper.id})
    db.expire_all()
    assert req.helper_id is None and p.referred_by is None and db.query(TeamInvite).count() == 0
    assert helper.id not in str(api.export_user_data(db, author.id))


# ---- opportunities and replication ---------------------------------------------------------
def test_opportunity_lifecycle(client, db, people):
    poster, me = people[0], people[1]
    past = {"kind": "grant", "title": "Old", "deadline": "2020-01-01"}
    assert client.post(f"{BASE}/opportunities", json=past, headers=auth(poster)).status_code == 400
    oid = client.post(f"{BASE}/opportunities", json={"kind": "grant", "title": "Call"}, headers=auth(poster)).json()["id"]
    assert client.get(f"{BASE}/opportunities", headers=auth(me)).json()[0]["poster_name"] == "P0"
    team = client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [people[2].id]}, headers=auth(me)).json()
    assert client.get(f"{BASE}/teams", headers=auth(me)).json()[0]["people"][0]["status"] == "invited"
    inv = client.get(f"{BASE}/team-invites", headers=auth(people[2])).json()[0]
    assert inv["inviter_name"] == "P1" and inv["opportunity_title"] == "Call"
    ans = f"{BASE}/team-invites/{team['invite_ids'][0]}/answer"
    assert client.post(ans, json={"accept": True}, headers=auth(me)).status_code == 404
    assert client.post(ans, json={"accept": True}, headers=auth(people[2])).status_code == 200
    assert client.post(ans, json={"accept": True}, headers=auth(people[2])).status_code == 409
    assert client.post(f"{BASE}/opportunities/{oid}/close", headers=auth(me)).status_code == 404
    assert client.post(f"{BASE}/opportunities/{oid}/close", headers=auth(poster)).json()["status"] == "closed"
    assert client.get(f"{BASE}/opportunities", headers=auth(me)).json() == []
    assert client.get(f"{BASE}/opportunities/mine", headers=auth(poster)).json()[0]["open"] is False
    assert client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [people[2].id]}, headers=auth(me)).status_code == 409


def test_opportunity_of_someone_who_blocked_me_does_not_exist(client, db, people):
    poster, me = people[0], people[1]
    oid = client.post(f"{BASE}/opportunities", json={"kind": "grant", "title": "Call"}, headers=auth(poster)).json()["id"]
    moderation.block(db, poster.id, me.id)
    db.commit()
    assert client.get(f"{BASE}/opportunities/{oid}/matches", headers=auth(me)).status_code == 404
    assert client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [people[2].id]}, headers=auth(me)).status_code == 404


def test_team_invites_have_a_weekly_budget(db, people):
    from agora.modules.missingpiece import opportunity

    calls = [Opportunity(poster_id=people[0].id, kind="grant", title=f"Call {i}", description="", fields=[])
             for i in range(contact.WEEKLY_TEAM_INVITE_CAP + 1)]
    db.add_all(calls)
    db.flush()
    for o in calls[:-1]:
        opportunity.form_team(db, o.id, people[1].id, [people[2].id])
    with pytest.raises(HTTPException) as e:
        opportunity.form_team(db, calls[-1].id, people[1].id, [people[2].id])
    assert e.value.detail == opportunity.CANNOT_INVITE


def test_replication_needs_independent_people(client, db, people, monkeypatch):
    owner, friend = people[0], people[1]
    body = {"subject_kind": "paper", "subject_id": "10.1/z", "title": "Fig 2"}
    assert client.post(f"{BASE}/replications", json={**body, "required_agreeing": 1}, headers=auth(owner)).status_code == 422
    cid = client.post(f"{BASE}/replications", json=body, headers=auth(owner)).json()["id"]
    assert client.post(f"{BASE}/replications", json=body, headers=auth(owner)).status_code == 409
    from agora.modules.matching import api as matching

    monkeypatch.setattr(matching, "coauthor_conflict", lambda _db, uid, _o, _l: "shared" if uid == friend.id else None)
    for u in people[1:3]:
        r = client.post(f"{BASE}/replications/{cid}/results", json={"outcome": "replicated"}, headers=auth(u))
        assert r.status_code == 201 and r.json()["independent"] is (u is not friend) and r.json()["badges"] == []
    r = client.post(f"{BASE}/replications/{cid}/results", json={"outcome": "replicated"}, headers=auth(people[3]))
    assert r.json()["badges"] == ["reproducible"]
    people[3].status = "banned"  # a banned account's report stops counting
    db.commit()
    assert api.badges_for(db, "paper", "10.1/z") == []


def test_replication_answers_and_history(client, db, people):
    owner, rep = people[0], people[1]
    cid = client.post(f"{BASE}/replications", json={"subject_kind": "post", "subject_id": "1", "title": "T"}, headers=auth(owner)).json()["id"]
    rid = client.post(f"{BASE}/replications/{cid}/results", json={"outcome": "partially", "report": "half"}, headers=auth(rep)).json()["id"]
    for text in ("Thanks", "Thanks a lot"):
        assert client.post(f"{BASE}/replications/results/{rid}/respond", json={"response": text}, headers=auth(owner)).status_code == 200
    assert client.post(f"{BASE}/replications/results/{rid}/respond", json={"response": " "}, headers=auth(owner)).status_code == 400
    assert len(notices(db, "missingpiece.replication_response")) == 1
    d = client.get(f"{BASE}/replications/{cid}", headers=auth(rep)).json()
    assert d["results"][0]["owner_response"] == "Thanks a lot" and d["reported_by_me"] and not d["mine"]
    client.post(f"{BASE}/replications/{cid}/close", headers=auth(owner))
    assert client.get(f"{BASE}/replications", headers=auth(rep)).json() == []
    assert client.get(f"{BASE}/replications?mine=true", headers=auth(rep)).json()[0]["status"] == "closed"
