"""`actor` on notifications: only allow-listed kinds with a named human actor, as the recipient may see them."""
from __future__ import annotations

from agora.core.notify import notify
from agora.modules.moderation import service as moderation
from tests.conftest import auth


def _items(client, user):
    return {i["kind"]: i for i in client.get("/v1/notifications", headers=auth(user)).json()["items"]}


def test_connect_request_names_the_sender(client, db, make_user):
    a, b = make_user("Ana"), make_user("Ben")
    assert client.post("/v1/requests", json={"to_user_id": b.id}, headers=auth(a)).status_code == 201
    item = _items(client, b)["connect_request"]
    assert item["actor"] == {"user_id": a.id, "display_name": "Ana"}


def test_actor_hidden_when_blocked_and_never_for_other_kinds(client, db, make_user):
    a, b = make_user("Ana"), make_user("Ben")
    notify(db, b.id, "connect_request", "New connect request", "", {"from_user_id": a.id})
    notify(db, b.id, "questions.answer", "New answer", "", {"from_user_id": a.id, "author_id": a.id})
    notify(db, b.id, "questions.vote", "Vote", "", {"voter_id": a.id, "user_id": a.id})
    db.commit()
    items = _items(client, b)
    assert items["connect_request"]["actor"]["user_id"] == a.id
    assert items["questions.answer"]["actor"] is None and items["questions.vote"]["actor"] is None
    moderation.block(db, a.id, b.id)
    db.commit()
    assert _items(client, b)["connect_request"]["actor"] is None


def test_group_invite_and_accept_carry_the_actor(client, db, make_user):
    a, b = make_user("Ana"), make_user("Ben")
    rid = client.post("/v1/requests", json={"to_user_id": b.id}, headers=auth(a)).json()["id"]
    assert client.post(f"/v1/requests/{rid}/accept", headers=auth(b)).status_code == 200
    assert _items(client, a)["request_accepted"]["actor"] == {"user_id": b.id, "display_name": "Ben"}
    gid = client.post("/v1/groups", json={"name": "Lab"}, headers=auth(a)).json()["id"]
    r = client.post(f"/v1/groups/{gid}/invites", json={"user_id": b.id}, headers=auth(a))
    assert r.status_code in (200, 201), r.text
    assert _items(client, b)["group_invite"]["actor"] == {"user_id": a.id, "display_name": "Ana"}
