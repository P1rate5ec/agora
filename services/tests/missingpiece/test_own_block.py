"""Nobody learns who was asked, or who is behind an unnamed question, by blocking or muting people and watching what
changes. One test per place where that was possible."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.matching import api as matching_api
from agora.modules.missingpiece import api, followup
from agora.modules.missingpiece import service as mp
from agora.modules.missingpiece.models import MPPing, MPRequest, OpportunityAsk
from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth
from tests.missingpiece.test_team_asks import BASE, ask, scene  # noqa: F401


def _stop(client, me, them, how):
    path = f"/v1/moderation/{'blocks' if how == 'block' else 'mutes'}/{them.id}"
    assert client.post(path, headers=auth(me)).status_code < 300


def _undo(client, me, them, how):
    path = f"/v1/moderation/{'blocks' if how == 'block' else 'mutes'}/{them.id}"
    assert client.delete(path, headers=auth(me)).status_code < 300


def _told(db, user, kind):
    db.expire_all()
    return db.query(NotificationItem).filter_by(user_id=user.id, kind=kind).count()


@pytest.fixture()
def pair(client, db, make_user):
    seeker, target = make_user("Seeker"), make_user("Target")
    client.patch("/v1/profile/me", json={"bio": "hello", "topics": ["h5n1 transmissibility"]}, headers=auth(target))
    matching_api.refresh_fingerprint(db, target.id)
    db.commit()
    return seeker, target


@pytest.mark.parametrize("how", ["block", "mute"])
def test_team_ask_count_does_not_change_with_my_own_block(client, db, pair, how):
    seeker, target = pair

    def asked(title):
        o = client.post(f"{BASE}/opportunities", json={"kind": "grant", "title": title}, headers=auth(seeker)).json()
        return o["id"], ask(client, seeker, o["id"]).json()["asked"]

    assert asked("h5n1 transmissibility")[1] == 1
    _stop(client, seeker, target, how)
    oid, n = asked("h5n1 transmissibility again")
    assert n == 1 and _told(db, target, "missingpiece.team_ask") == 1  # counted, not delivered
    row = db.query(OpportunityAsk).filter_by(opportunity_id=oid).one()
    _undo(client, seeker, target, how)
    assert [a["opportunity"]["id"] for a in client.get(f"{BASE}/team-asks", headers=auth(target)).json()] != [oid]
    assert client.post(f"{BASE}/team-asks/{row.id}/answer", json={"interested": True}, headers=auth(target)).status_code == 404
    assert len(api.export_user_data(db, target.id)["team_asks_received"]) == 1


def test_the_weekly_limit_does_not_give_a_withheld_ask_away(client, db, pair):
    """The limit is three a week: with the block, the fourth ask must still find nobody."""
    seeker, target = pair
    counts = []
    for i in range(4):
        if i == 1:
            _stop(client, seeker, target, "block")
        o = client.post(f"{BASE}/opportunities", json={"kind": "grant", "title": f"h5n1 transmissibility {i}"}, headers=auth(seeker)).json()
        counts.append(ask(client, seeker, o["id"]).json()["asked"])
    assert counts == [1, 1, 1, 0]
    assert client.get(f"{BASE}/settings", headers=auth(target)).json()["asked_this_week"] == 1  # what really reached them


@pytest.mark.parametrize("how", ["block", "mute"])
def test_request_count_does_not_change_with_my_own_block(client, db, pair, how):
    seeker, target = pair
    _stop(client, seeker, target, how)
    r = client.post(f"{BASE}/requests", json={"title": "h5n1 transmissibility", "visibility": "board"}, headers=auth(seeker)).json()
    mine = client.get(f"{BASE}/requests/{r['id']}", headers=auth(seeker)).json()
    assert mine["asked"] == 1 and _told(db, target, "missingpiece.ping") == 0
    assert client.get(f"{BASE}/inbox", headers=auth(target)).json() == []
    assert followup.metrics(db)["asked"] == 0
    assert api.export_user_data(db, target.id)["pings_received"] == []
    _undo(client, seeker, target, how)
    seen = client.get(f"{BASE}/requests/{r['id']}", headers=auth(target)).json()
    assert seen["my_status"] is None
    # they find it on the board themselves: an ordinary offer
    assert client.post(f"{BASE}/requests/{r['id']}/respond", json={"response": "help"}, headers=auth(target)).status_code == 200
    assert db.query(MPPing).one().source == "board"


def test_the_other_side_can_still_say_no(client, db, pair):
    seeker, target = pair
    _stop(client, target, seeker, "block")
    r = client.post(f"{BASE}/requests", json={"title": "h5n1 transmissibility"}, headers=auth(seeker)).json()
    assert client.get(f"{BASE}/requests/{r['id']}", headers=auth(seeker)).json()["asked"] == 0


def test_a_declined_team_invite_is_final(client, db, scene):  # noqa: F811
    _, seeker, fits, oid = scene
    ask(client, seeker, oid)
    f = fits[0]
    aid = client.get(f"{BASE}/team-asks", headers=auth(f)).json()[0]["ask_id"]
    client.post(f"{BASE}/team-asks/{aid}/answer", json={"interested": True}, headers=auth(f))
    team = client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [f.id]}, headers=auth(seeker))
    assert team.status_code == 201
    again = client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [f.id]}, headers=auth(seeker))
    assert again.status_code == 409  # one open invite at a time
    invite = team.json()["invite_ids"][0]
    assert client.post(f"{BASE}/team-invites/{invite}/answer", json={"accept": False}, headers=auth(f)).status_code == 200
    assert client.post(f"{BASE}/opportunities/{oid}/team", json={"user_ids": [f.id]}, headers=auth(seeker)).status_code == 409
    assert _told(db, f, "missingpiece.team_invite") == 1
    assert client.get(f"{BASE}/opportunities/{oid}/ask", headers=auth(seeker)).json()["interested"] == []


def test_a_helper_is_invited_to_a_group_once_in_two_weeks(client, db, make_user, monkeypatch):
    a, h = make_user("A"), make_user("H")
    g = groups.create_group(db, "G", a.id)
    db.commit()
    monkeypatch.setattr(mp, "search_people", lambda *_a, **_k: [{"user_id": h.id, "score": .5, "why": ""}])
    r = client.post(f"{BASE}/requests", json={"title": "stuck"}, headers=auth(a)).json()
    client.post(f"{BASE}/requests/{r['id']}/respond", json={"response": "help"}, headers=auth(h))

    def invite():
        return client.post(f"{BASE}/requests/{r['id']}/helpers/{h.id}/invite", json={"group_id": g.id}, headers=auth(a)).status_code

    assert invite() == 200
    for i in client.get("/v1/groups/invites/mine", headers=auth(h)).json():
        client.post(f"/v1/groups/invites/{i['id']}/decline", headers=auth(h))
    assert invite() == 409 and _told(db, h, "group_invite") == 1
    db.query(MPPing).one().group_invited_at = utcnow() - timedelta(days=15)
    db.commit()
    assert invite() == 200


def test_a_request_ends_after_sixty_days_even_before_the_job_runs(client, db, make_user, monkeypatch):
    a, h = make_user("A"), make_user("H")
    monkeypatch.setattr(mp, "search_people", lambda *_a, **_k: [{"user_id": h.id, "score": .5, "why": ""}])
    r = client.post(f"{BASE}/requests", json={"title": "stuck", "visibility": "board"}, headers=auth(a)).json()
    db.query(MPRequest).one().created_at = utcnow() - timedelta(days=61)
    db.commit()
    assert client.get(f"{BASE}/inbox", headers=auth(h)).json() == [] == client.get(f"{BASE}/board", headers=auth(h)).json()
    assert client.post(f"{BASE}/requests/{r['id']}/respond", json={"response": "help"}, headers=auth(h)).status_code == 409
    assert client.get(f"{BASE}/requests/{r['id']}", headers=auth(a)).json()["status"] == "expired"
