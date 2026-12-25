"""The waiting period after a declined or withdrawn connect request."""
from datetime import timedelta

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.requests import api, waiting
from agora.modules.requests.models import ConnectRequest
from tests.conftest import auth


def send(client, a, b):
    return client.post("/v1/requests", json={"to_user_id": b.id}, headers=auth(a))


def answer(client, a, b, action, who):
    r = send(client, a, b)
    assert r.status_code == 201, r.text
    r2 = client.post(f"/v1/requests/{r.json()['id']}/{action}", headers=auth(who))
    assert r2.status_code == 200, r2.text
    return r.json()["id"]


def age(db, request_id, days):
    """Move an answered request `days` into the past."""
    db.expire_all()
    row = db.get(ConnectRequest, request_id)
    row.responded_at = utcnow() - timedelta(days=days)
    row.created_at = row.responded_at
    db.commit()


def wait_days(response):
    from datetime import datetime

    assert response.status_code == 429, response.text
    text = response.json()["detail"]
    assert text.startswith("You can ask again on ") and text.endswith(".")
    day = datetime.strptime(text.removeprefix("You can ask again on ").removesuffix("."), "%d %B %Y").date()
    return (day - utcnow().date()).days


def test_declined_sender_waits_30_days(client, db, make_user):
    a, b = make_user("A"), make_user("B")
    rid = answer(client, a, b, "decline", b)
    assert wait_days(send(client, a, b)) in (30, 31)
    age(db, rid, 29)
    assert send(client, a, b).status_code == 429
    age(db, rid, 31)
    assert send(client, a, b).status_code == 201


def test_withdrawn_sender_waits_less(client, db, make_user):
    a, b = make_user("A"), make_user("B")
    rid = answer(client, a, b, "withdraw", a)
    assert wait_days(send(client, a, b)) in (7, 8)
    age(db, rid, 9)
    assert send(client, a, b).status_code == 201


def test_repeat_decline_waits_longer(client, db, make_user):
    a, b = make_user("A"), make_user("B")
    first = answer(client, a, b, "decline", b)
    age(db, first, 100)
    second = answer(client, a, b, "decline", b)
    assert wait_days(send(client, a, b)) in (60, 61)
    age(db, second, 62)
    assert send(client, a, b).status_code == 201


def test_waits_are_configurable(client, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_REQUESTS_DECLINE_COOLDOWN_DAYS", "3")
    monkeypatch.setenv("AGORA_REQUESTS_WITHDRAW_COOLDOWN_DAYS", "0")
    a, b, c = make_user("A"), make_user("B"), make_user("C")
    answer(client, a, b, "decline", b)
    assert wait_days(send(client, a, b)) in (3, 4)
    answer(client, a, c, "withdraw", a)
    assert send(client, a, c).status_code == 201


def test_the_one_who_declined_can_reach_out_and_accepting_clears_it(client, db, make_user):
    a, b = make_user("A"), make_user("B")
    answer(client, a, b, "decline", b)
    answer(client, b, a, "accept", a)
    db.expire_all()
    assert api.are_connected(db, a.id, b.id)
    client.delete(f"/v1/requests/connections/{b.id}", headers=auth(a))
    assert send(client, a, b).status_code == 201


def test_blocks_win_over_the_waiting_period(client, make_user):
    a, b = make_user("A"), make_user("B")
    answer(client, a, b, "decline", b)
    assert client.post(f"/v1/moderation/blocks/{a.id}", headers=auth(b)).status_code < 300
    r = send(client, a, b)
    assert r.status_code == 403 and "ask again" not in r.json()["detail"]


def test_group_interview_is_not_a_way_round(client, db, make_user):
    admin, b = make_user("A"), make_user("B")
    answer(client, admin, b, "decline", b)
    g = groups.create_group(db, "Lab", admin.id, [])
    db.commit()
    body = {"group_id": g.id, "newcomer_id": b.id}
    assert wait_days(client.post("/v1/requests/group-interviews", json=body, headers=auth(admin))) in (30, 31)


def test_group_interview_when_the_person_asked_to_join(client, db, make_user):
    admin, b = make_user("A"), make_user("B")
    answer(client, admin, b, "decline", b)
    g = groups.create_group(db, "Lab", admin.id, [])
    db.commit()
    assert client.post(f"/v1/groups/{g.id}/join-requests", json={}, headers=auth(b)).status_code < 300
    body = {"group_id": g.id, "newcomer_id": b.id}
    assert client.post("/v1/requests/group-interviews", json=body, headers=auth(admin)).status_code == 201


def test_agents_path_uses_the_same_rule(client, db, make_user):
    import pytest
    from fastapi import HTTPException

    a, b = make_user("A"), make_user("B")
    answer(client, a, b, "decline", b)
    with pytest.raises(HTTPException):
        api.create_request(db, a.id, b.id)
    assert waiting.ask_again_on(db, b.id, a.id) is None
