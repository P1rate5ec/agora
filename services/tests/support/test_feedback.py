"""The "How is Agora working for you?" form: a ticket of its own topic, answered in the one staff queue."""
from __future__ import annotations

from tests.conftest import auth

URL = "/v1/support/feedback"


def test_feedback_lands_in_the_staff_queue_and_can_be_answered(client, make_user):
    m, staff = make_user(), make_user()
    t = client.post(URL, headers=auth(m), json={"rating": 4, "text": "Search is good."})
    assert t.status_code == 201 and t.json()["category"] == "feedback"
    assert t.json()["subject"] == "How Agora is working: Well (4 of 5)" and t.json()["messages"][0]["body"] == "Search is good."
    q = client.get("/v1/support/queue?category=feedback", headers=auth(staff, "moderator")).json()["items"]
    assert [x["id"] for x in q] == [t.json()["id"]]
    assert client.get("/v1/support/queue?category=bug", headers=auth(staff, "moderator")).json()["items"] == []
    r = client.post(f"/v1/support/queue/{q[0]['id']}/reply", headers=auth(staff, "moderator"), json={"body": "Thank you."})
    assert r.status_code == 200
    assert client.get(f"/v1/support/tickets/{q[0]['id']}", headers=auth(m)).json()["messages"][1]["body"] == "Thank you."


def test_text_is_optional_and_the_rating_is_checked(client, make_user):
    m = make_user()
    assert client.post(URL, json={"rating": 3}).status_code == 401
    assert client.post(URL, headers=auth(m), json={"text": "no rating"}).status_code == 422
    assert client.post(URL, headers=auth(m), json={"rating": 6}).status_code == 422
    assert client.post(URL, headers=auth(m), json={"rating": 1}).json()["messages"][0]["body"] == "(no comment)"


def test_feedback_never_uses_up_a_request_for_help(client, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_SUPPORT_DAILY_CAP", "1")
    m = make_user()
    assert [client.post(URL, headers=auth(m), json={"rating": 5}).status_code for _ in range(3)] == [201, 201, 429]
    help_ = {"category": "bug", "subject": "Search is slow", "body": "It takes ten seconds."}
    assert client.post("/v1/support/tickets", headers=auth(m), json=help_).status_code == 201
    assert client.post("/v1/support/tickets", headers=auth(m), json={**help_, "category": "feedback"}).status_code == 422
    assert "feedback" not in client.get("/v1/support/categories").json()["categories"]
