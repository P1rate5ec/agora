"""Routes that hand out something used at once have saved it before the answer leaves."""
from __future__ import annotations

import pytest

from agora.core import groups, sideeffects
from agora.core.db import get_db, session_factory
from agora.core.models import Group
from tests.conftest import auth
from tests.signedskills.helpers import Signer


@pytest.fixture
def only_route_commits(client):
    """The request's own late commit never happens: what is stored afterwards was stored by the route."""
    seen: list[list[str]] = []

    def late():
        db = session_factory()()
        try:
            yield db
            seen.append(list(db.info.get(sideeffects._PENDING, [])))
            db.rollback()
        finally:
            db.close()

    client.app.dependency_overrides[get_db] = late
    yield seen
    client.app.dependency_overrides.pop(get_db, None)


def test_a_new_bot_and_its_secret_are_saved_before_the_answer(client, make_user, only_route_commits):
    u = make_user("Ada")
    bot = client.post("/v1/bots", json={"name": "Helper", "webhook_url": "https://bots.example.org/hook"}, headers=auth(u)).json()
    assert bot["webhook_secret"]
    got = client.get(f"/v1/bots/{bot['id']}", headers=auth(u))
    assert got.status_code == 200
    r = client.post(f"/v1/bots/{bot['id']}/rotate-secret", json={"overlap_hours": 5}, headers=auth(u))
    assert client.get(f"/v1/bots/{bot['id']}", headers=auth(u)).json()["old_secret_valid_until"] == r.json()["old_secret_valid_until"]


def test_a_signing_key_is_saved_before_the_answer(client, make_user, only_route_commits):
    u, s = make_user("Ada"), Signer()
    assert client.put("/v1/signedskills/keys/me", json=s.key_body(u.id), headers=auth(u)).status_code == 200
    assert client.get("/v1/signedskills/keys/me", headers=auth(u)).json()["public_key"] == s.pub


def test_a_personal_ai_is_saved_before_the_answer(client, make_user, only_route_commits):
    u = make_user("Ada")
    assert client.put("/v1/agents/settings", json={"ai_opt_in": True}, headers=auth(u)).status_code == 200
    r = client.post("/v1/agents/personal", json={}, headers=auth(u))
    assert r.status_code == 200, r.text
    assert client.get("/v1/agents/personal", headers=auth(u)).json()["id"] == r.json()["id"]


def test_side_effects_wait_for_the_commit_after_the_answer(client, db, make_user, only_route_commits):
    from agora.modules.bots import webhook

    hook = webhook.FakeWebhookClient()
    webhook.set_webhook_client(hook)
    try:
        u = make_user("Ada")
        bot = client.post("/v1/bots", json={"name": "Helper", "webhook_url": "https://bots.example.org/hook"}, headers=auth(u)).json()
        assert client.post(f"/v1/bots/{bot['id']}/test", headers=auth(u)).status_code == 202
        assert hook.sent == [] and only_route_commits[-1]  # saved, still to be sent
        sideeffects.drain(db)
        assert len(hook.sent) == 1
    finally:
        webhook.set_webhook_client(None)


def test_an_error_saves_nothing(client, db, make_user, only_route_commits, monkeypatch):
    from agora.modules.agents import personal

    u = make_user("Ada")

    def half(db, user_id, name):
        groups.create_group(db, "Half done", user_id)
        raise RuntimeError("stop")

    monkeypatch.setattr(personal, "create_personal", half)
    with pytest.raises(RuntimeError):
        client.post("/v1/agents/personal", json={}, headers=auth(u))
    assert db.query(Group).filter_by(name="Half done").count() == 0
