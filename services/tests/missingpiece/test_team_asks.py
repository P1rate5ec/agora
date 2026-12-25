"""Opportunities: asking people in private, forming a team without telling on anyone, and full pages."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.missingpiece import api, contact, followup, service
from agora.modules.missingpiece.models import (
    MPPing,
    MPRequest,
    OpportunityAsk,
    ReplicationChallenge,
    TeamInvite,
)
from agora.modules.moderation import service as moderation
from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth

BASE = "/v1/missingpiece"


@pytest.fixture
def scene(client, db, make_user, monkeypatch):
    """A poster, someone who looks for a team, and four members whose PUBLIC profile says nothing."""
    poster, seeker, *fits = [make_user(n) for n in ("Poster", "Seeker", "Fit0", "Fit1", "Fit2", "Fit3")]
    basis: list[str] = []

    def search(_db, _t, exclude, limit, _viewer, basis_="public", **kw):
        kind = kw.get("basis", basis_)
        basis.append(kind)
        return [{"user_id": u.id, "score": .5, "why": "Works close to this"} for u in fits if u.id not in exclude][:limit] if kind == "matching" else []

    monkeypatch.setattr(service, "search_people", search)
    r = client.post(f"{BASE}/opportunities", json={"kind": "grant", "title": "Seed fund"}, headers=auth(poster))
    return poster, seeker, fits, r.json()["id"]


def ask(client, who, oid):
    return client.post(f"{BASE}/opportunities/{oid}/ask", headers=auth(who))


def test_only_people_who_say_yes_become_visible_and_can_be_invited(client, db, scene):
    poster, seeker, fits, oid = scene
    assert client.get(f"{BASE}/opportunities/{oid}/matches", headers=auth(seeker)).json() == []
    r = ask(client, seeker, oid)
    assert r.status_code == 200, r.text
    assert (r.json()["asked"], r.json()["interested"], r.json()["can_ask"]) == (4, [], False)
    assert not any(u.id in r.text or u.display_name in r.text for u in fits)
    assert client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [fits[0].id]}, headers=auth(seeker)).status_code == 400

    got = client.get(f"{BASE}/team-asks", headers=auth(fits[0])).json()[0]
    assert (got["asker_name"], got["opportunity"]["title"], got["status"]) == ("Seeker", "Seed fund", "asked")
    url = f"{BASE}/team-asks/{got['ask_id']}/answer"
    assert client.post(url, json={"interested": True}, headers=auth(fits[1])).status_code == 404
    for yes in (True, False, True):  # changing my mind rings them once only
        assert client.post(url, json={"interested": yes}, headers=auth(fits[0])).status_code == 200
    other = client.get(f"{BASE}/team-asks", headers=auth(fits[1])).json()[0]["ask_id"]
    client.post(f"{BASE}/team-asks/{other}/answer", json={"interested": False}, headers=auth(fits[1]))

    seen = client.get(f"{BASE}/opportunities/{oid}/ask", headers=auth(seeker))
    assert [p["display_name"] for p in seen.json()["interested"]] == ["Fit0"] and seen.json()["asked"] == 4
    assert fits[1].id not in seen.text and "declin" not in seen.text
    assert client.get(f"{BASE}/opportunities/{oid}/ask", headers=auth(poster)).json()["asked"] == 0  # not theirs to know
    sent = client.get(f"{BASE}/team-asks/sent", headers=auth(seeker)).json()
    assert sent[0]["opportunity"]["title"] == "Seed fund" and sent[0]["interested"][0]["display_name"] == "Fit0"
    db.expire_all()
    assert db.query(NotificationItem).filter_by(user_id=seeker.id, kind="missingpiece.team_interest").count() == 1

    team = client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [fits[0].id]}, headers=auth(seeker))
    assert team.status_code == 201, team.text
    assert client.get(f"{BASE}/opportunities/{oid}/ask", headers=auth(seeker)).json()["interested"][0]["invited"] is True
    assert client.get(f"{BASE}/team-asks", headers=auth(fits[0])).json() == []  # the invite took its place
    ans = client.post(f"{BASE}/team-invites/{team.json()['invite_ids'][0]}/answer", json={"accept": True}, headers=auth(fits[0]))
    assert ans.status_code == 200


def test_someone_who_says_yes_later_joins_the_same_team(client, db, scene, monkeypatch):
    _poster, seeker, fits, oid = scene
    ask(client, seeker, oid)
    asks = {u.id: client.get(f"{BASE}/team-asks", headers=auth(u)).json()[0]["ask_id"] for u in fits}
    say_yes = lambda u: client.post(f"{BASE}/team-asks/{asks[u.id]}/answer", json={"interested": True}, headers=auth(u))
    team = lambda who, u, gid=None: client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [u.id], "group_id": gid}, headers=auth(who))
    say_yes(fits[0])
    gid = team(seeker, fits[0]).json()["group_id"]
    say_yes(fits[1])
    assert client.get(f"{BASE}/opportunities/{oid}/ask", headers=auth(seeker)).json()["team"]["group_id"] == gid
    assert team(seeker, fits[1], gid).json()["group_id"] == gid
    assert team(seeker, fits[1], gid).status_code == 409
    assert team(seeker, fits[1], "someone-elses").status_code == 404
    assert len(client.get(f"{BASE}/teams", headers=auth(seeker)).json()[0]["people"]) == 2


def test_asks_share_the_weekly_budget_and_the_contact_rule(client, db, scene):
    _poster, seeker, fits, oid = scene
    contact.set_pings_enabled(db, fits[0].id, False)
    moderation.block(db, fits[1].id, seeker.id)
    db.add_all([MPPing(request_id=f"r{i}", user_id=fits[2].id) for i in range(2)]
               + [OpportunityAsk(opportunity_id="old", asker_id="x", user_id=fits[2].id)])
    db.commit()
    assert ask(client, seeker, oid).json()["asked"] == 1
    assert [a.user_id for a in db.query(OpportunityAsk).filter_by(opportunity_id=oid)] == [fits[3].id]
    assert contact.pings_this_week(db, fits[3].id) == 1


def test_asking_again_waits_three_days(client, db, scene):
    _poster, seeker, _fits, oid = scene
    ask(client, seeker, oid)
    assert ask(client, seeker, oid).status_code == 409
    for a in db.query(OpportunityAsk):
        a.created_at = utcnow() - timedelta(days=4)
    db.commit()
    again = ask(client, seeker, oid)
    assert again.status_code == 200 and again.json()["asked"] == 4  # nobody is asked twice


def test_a_block_or_a_closed_call_ends_an_ask(client, db, scene):
    poster, seeker, fits, oid = scene
    ask(client, seeker, oid)
    aid = client.get(f"{BASE}/team-asks", headers=auth(fits[0])).json()[0]["ask_id"]
    moderation.block(db, fits[0].id, seeker.id)
    db.commit()
    assert client.get(f"{BASE}/team-asks", headers=auth(fits[0])).json() == []
    assert client.post(f"{BASE}/team-asks/{aid}/answer", json={"interested": True}, headers=auth(fits[0])).status_code == 404
    client.post(f"{BASE}/opportunities/{oid}/close", headers=auth(poster))
    assert client.get(f"{BASE}/team-asks", headers=auth(fits[1])).json() == []
    assert ask(client, seeker, oid).status_code == 409


def test_agents_cannot_ask_and_erasure_is_complete(client, db, scene, make_user):
    poster, seeker, fits, oid = scene
    assert ask(client, make_user("Bot", is_agent=True), oid).status_code == 403
    ask(client, seeker, oid)
    sent = api.export_user_data(db, seeker.id)["team_asks_sent"]
    assert len(sent) == 4 and not any(u.id in str(sent) for u in fits)
    assert api.export_user_data(db, fits[0].id)["team_asks_received"]
    assert followup.metrics(db)["team_asks"] == 4
    events.publish(db, "user.deleted", {"user_id": fits[0].id})
    assert db.query(OpportunityAsk).count() == 3
    events.publish(db, "user.deleted", {"user_id": poster.id})
    assert db.query(OpportunityAsk).count() == 0


# ---- blocks between other people, and what a try costs
def _public(monkeypatch, users):
    monkeypatch.setattr(service, "search_people", lambda _d, _t, ex, limit, _v, basis="public": [
        {"user_id": u.id, "score": .5, "why": ""} for u in users])


def test_forming_a_team_says_nothing_about_blocks_between_others(client, db, scene, monkeypatch):
    _poster, seeker, fits, oid = scene
    _public(monkeypatch, fits)
    moderation.block(db, fits[0].id, fits[1].id)
    db.commit()
    r = client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [fits[0].id, fits[1].id]}, headers=auth(seeker))
    assert r.status_code == 201
    first, second = r.json()["invite_ids"]
    answer = lambda i, u: client.post(f"{BASE}/team-invites/{i}/answer", json={"accept": True}, headers=auth(u))
    assert answer(first, fits[0]).status_code == 200
    late = answer(second, fits[1])  # someone inside blocked them: they are not let in, and not told why
    assert late.status_code == 409 and "block" not in late.text


def test_refused_tries_are_counted(client, db, scene, monkeypatch, make_user):
    _poster, seeker, fits, oid = scene
    codes = [client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [f"u{i}"]}, headers=auth(seeker)).status_code for i in range(21)]
    assert codes == [400] * 20 + [429]
    r = MPRequest(author_id=seeker.id, title="T")
    db.add(r)
    db.flush()
    db.add(MPPing(request_id=r.id, user_id=fits[0].id))
    db.commit()
    codes = [client.post(f"{BASE}/requests/{r.id}/refer", json={"user_id": f"u{i}"}, headers=auth(fits[0])).status_code for i in range(16)]
    assert codes == [400] * 15 + [429]


def test_hidden_rows_do_not_shorten_a_page(client, db, make_user):
    me, authors = make_user("Me"), [make_user(f"W{i}") for i in range(7)]
    for i, w in enumerate(authors):
        at = utcnow() - timedelta(minutes=i)
        r = MPRequest(author_id=w.id, title=f"t{i}", visibility="board", created_at=at)
        db.add_all([r, ReplicationChallenge(subject_kind="paper", subject_id=str(i), owner_id=w.id, title="c", created_at=at),
                    TeamInvite(opportunity_id="o", group_id=f"g{i}", inviter_id=w.id, user_id=me.id)])
        db.flush()
        db.add(MPPing(request_id=r.id, user_id=me.id, created_at=at))
    moderation.block(db, me.id, authors[1].id)
    authors[4].status = "deactivated"
    db.commit()
    for path in ("inbox", "board", "replications"):
        pages = [client.get(f"{BASE}/{path}", params={"limit": 3, "offset": o}, headers=auth(me)).json() for o in (0, 3, 6)]
        assert [len(p) for p in pages] == [3, 2, 0], path
        assert len({x["id"] for p in pages for x in p}) == 5


def test_a_report_is_not_independent_until_checked(db, make_user):
    from agora.modules.missingpiece.models import ReplicationResult
    r = ReplicationResult(challenge_id="c", user_id=make_user("R").id, outcome="replicated")
    db.add(r)
    db.flush()
    assert r.independent is False
