"""Adding bots to groups, their settings, each member's own choice, and what the pages say about them."""
import json

import pytest

from agora.core import groups as core
from agora.core import sideeffects
from agora.modules.bots import service
from agora.modules.bots.models import BotInstall, BotShare
from tests.bots.helpers import DOWN, bot_row, install, posts, register, rows, say, sent_text
from tests.conftest import auth


def _patch(client, w, bot_id, config, by=None):
    return client.patch(f"/v1/bots/groups/{w.g.id}/{bot_id}", json={"config": config}, headers=auth(by or w.a))


@pytest.mark.parametrize("key,config,words", [
    ("arxiv_watcher", {"interval_seconds": "x"}, "How often"), ("arxiv_watcher", {"interval_seconds": 5}, "How often"),
    ("arxiv_watcher", {"interval_seconds": True}, "How often"),
    ("paper_of_the_day", {"topics": "bayes"}, "give a list"), ("paper_of_the_day", {"topics": [{"a": 1}]}, "write text"),
    ("paper_of_the_day", {"topics": [str(i) for i in range(9)]}, "at most 8"),
    ("paper_of_the_day", {"topics": ["x" * 61]}, "at most 60"), ("skill_swap", {"topic": ["a"]}, "write text"),
    ("matcher", {"topic": "x"}, "no setting"), ("reading_group", {"receive_all": True}, "no setting")])
def test_wrong_settings_are_refused_in_plain_words(client, w, key, config, words):
    r = client.post(f"/v1/bots/groups/{w.g.id}", json={"builtin_key": key, "config": config}, headers=auth(w.a))
    assert r.status_code == 400 and words in r.json()["detail"]


def test_settings_can_be_rendered_and_changed_one_at_a_time(client, db, w, chat):
    d = install(client, w, builtin_key="paper_of_the_day", config={"topics": [" bayes ", "Bayes", "priors"], "topic": "papers"})
    assert d["config"] == {"topics": ["bayes", "priors"], "topic": "papers"}
    fields = {f["key"]: f for f in d["bot"]["settings_schema"]}
    assert fields["interval_seconds"]["options"][0] == {"value": 86400, "label": "Every day"}
    assert {f["type"] for f in fields.values()} == {"list", "choice", "text"}
    r = _patch(client, w, d["bot_id"], {"interval_seconds": "604800"}).json()
    assert r["config"] == {"topics": ["bayes", "priors"], "topic": "papers", "interval_seconds": 604800}
    assert {"label": "How often", "value": "Once a week"} in r["config_labels"]
    assert _patch(client, w, d["bot_id"], {"topics": None}).json()["config"].keys() == {"topic", "interval_seconds"}
    assert _patch(client, w, d["bot_id"], {"topics": ["x"]}, by=w.b).status_code == 403
    assert _patch(client, w, "nope", {}).status_code == 404


def test_every_bot_explains_itself(client, w):
    bots = client.get("/v1/bots/directory", headers=auth(w.b)).json()
    assert len(bots) == 5
    for b in bots:
        assert b["permissions"]["sees"] and b["permissions"]["does"] and b["permissions"]["warning"] is None
        assert b["review"] == {"state": "agora", "label": "Made by Agora"} and b["help"] and b["status_label"] == "On"
    reg = register(client, w.b, is_public=True)
    b = client.get("/v1/bots/directory", headers=auth(w.a)).json()[-1]
    assert b["review"]["label"] == "Not checked by Agora" and "Not run by Agora" in b["permissions"]["warning"]
    assert "@helper or /help" in b["permissions"]["sees"][0]
    assert "webhook_url" not in b and reg["webhook_secret"] not in json.dumps(b)
    text = json.dumps(bots).lower()
    assert "zulip" not in text and "webhook" not in text


def test_member_messages_are_shared_only_with_consent(client, db, w, chat, server):
    from agora.modules.notifications.models import NotificationItem

    bot = register(client, w.a)
    install(client, w, bot["id"])
    db.expire_all()
    note = db.query(NotificationItem).filter_by(user_id=w.b.id, kind="bots.installed").one()
    assert "not run by Agora" in note.body
    url = f"/v1/bots/groups/{w.g.id}/{bot['id']}/sharing"
    assert client.post(url, json={"allow": True}, headers=auth(w.b)).status_code == 409  # it does not ask for them
    _patch(client, w, bot["id"], {"receive_all": True})
    assert db.query(NotificationItem).filter_by(user_id=w.b.id, kind="bots.installed").count() == 2
    db.commit()
    say(db, w, w.b, "nobody asked me")
    say(db, w, w.a, "not even the admin who added it")
    assert server.sent == []
    r = client.post(url, json={"allow": True}, headers=auth(w.b)).json()
    assert r["my_messages_shared"] is True and r["shares_all_messages"] is True
    assert client.get(f"/v1/bots/groups/{w.g.id}", headers=auth(w.a)).json()[0]["my_messages_shared"] is False
    db.commit()
    say(db, w, w.b, "this one may go")
    say(db, w, w.a, "this one not")
    assert [sent_text(server, i) for i in range(len(server.sent))] == ["this one may go"]
    server.results = [DOWN]
    say(db, w, w.b, "changed my mind")
    client.post(url, json={"allow": False}, headers=auth(w.b))
    assert [r.status for r in rows(db)] == ["delivered", "cancelled"]  # a waiting one is taken back too
    say(db, w, w.b, "private again")
    assert len(server.sent) == 2
    client.post(url, json={"allow": True}, headers=auth(w.b))
    _patch(client, w, bot["id"], {"receive_all": False})
    _patch(client, w, bot["id"], {"receive_all": True})
    db.expire_all()
    assert db.query(BotShare).count() == 0  # asked again after it was off
    assert client.post(url, json={"allow": True}, headers=auth(w.c)).status_code == 403


def test_sender_and_owner_who_blocked_each_other(client, db, w, server, monkeypatch):
    import agora.modules.moderation.api as mod

    bot = register(client, w.a)
    install(client, w, bot["id"])
    monkeypatch.setattr(mod, "is_blocked", lambda _db, x, y: {x, y} == {w.a.id, w.b.id})
    db.commit()
    say(db, w, w.b, "@helper hi")
    assert server.sent == []


def test_shared_command_goes_to_the_older_bot_and_the_page_says_so(client, db, w, server):
    first = register(client, w.a)
    second = register(client, w.b, name="Second", webhook_url="https://second.example.org/hook")
    install(client, w, first["id"])
    d = install(client, w, second["id"])
    assert d["bot"]["shadowed_commands"] == ["help"]
    db.commit()
    say(db, w, w.b, "/help me")
    say(db, w, w.b, "@second help me")
    assert [u for u, _b, _h in server.sent] == ["https://bots.example.org/hook", "https://second.example.org/hook"]


def test_group_limit_and_duplicate(client, db, w, chat):
    for b in ("matcher", "skill_swap"):
        install(client, w, builtin_key=b)
    assert client.post(f"/v1/bots/groups/{w.g.id}", json={"builtin_key": "matcher"}, headers=auth(w.a)).status_code == 409
    for i in range(8):
        db.add(BotInstall(group_id=w.g.id, bot_id=f"b{i}", installed_by=w.a.id))
    db.commit()
    r = client.post(f"/v1/bots/groups/{w.g.id}", json={"builtin_key": "arxiv_watcher"}, headers=auth(w.a))
    assert r.status_code == 409 and "10" in r.json()["detail"]
    assert client.post(f"/v1/bots/groups/{w.g.id}", json={}, headers=auth(w.a)).status_code == 400


def test_bot_account_joins_and_leaves_the_private_channel(client, db, w, chat):
    d = install(client, w, builtin_key="skill_swap")
    zid = bot_row(db, d["bot_id"]).zulip_bot_user_id
    members = chat.channels[w.g.zulip_channel_id]["members"]
    assert zid in members
    client.delete(f"/v1/bots/groups/{w.g.id}/{d['bot_id']}", headers=auth(w.a))
    assert zid not in chat.channels[w.g.zulip_channel_id]["members"]
    assert client.delete(f"/v1/bots/groups/{w.g.id}/{d['bot_id']}", headers=auth(w.a)).status_code == 404


def test_bot_added_while_the_channel_is_still_being_made(db, make_user, chat):
    a = make_user("Ada")
    g = core.create_group(db, "New", a.id, [], ai_policy="post")
    inst = service.install(db, g.id, a.id, None, "matcher", {})
    db.commit()  # channel, bot account and membership are all made after this commit
    db.refresh(g)
    assert bot_row(db, inst.bot_id).zulip_bot_user_id in chat.channels[g.zulip_channel_id]["members"]


def test_chat_account_belongs_to_agora_and_its_key_is_encrypted(client, db, w, chat):
    bot = register(client, w.a)
    assert all(args[0] is None for args, _k in chat.called("create_bot"))  # never the person who registered it
    b = bot_row(db, bot["id"])
    assert b.api_key_enc.startswith("enc:v1:")
    known = {}
    chat.register_bot_key = lambda zid, email, key: known.update({email: key})  # like the real bridge after a restart
    install(client, w, builtin_key="skill_swap")
    say(db, w, w.b, "/swap list")
    (_args, kw), = chat.called("send_channel_message")
    assert kw["as_bot"] in known and known[kw["as_bot"]].startswith("key")


def test_engine_outage_does_not_break_the_page_and_is_repaired_later(client, db, w, chat, monkeypatch):
    real = chat.create_bot
    monkeypatch.setattr(chat, "create_bot", lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
    assert client.get("/v1/bots/directory", headers=auth(w.a)).status_code == 200
    d = install(client, w, builtin_key="skill_swap")
    assert bot_row(db, d["bot_id"]).zulip_bot_user_id is None
    monkeypatch.setattr(chat, "create_bot", real)
    from datetime import timedelta

    from agora.core.ids import utcnow
    sideeffects.run_pending(db, utcnow() + timedelta(minutes=5))
    db.commit()
    assert bot_row(db, d["bot_id"]).zulip_bot_user_id in chat.channels[w.g.zulip_channel_id]["members"]
    say(db, w, w.b, "/swap list")
    assert "No skills listed" in posts(chat, w)[-1]


def test_post_waits_for_the_engine_and_is_sent_once(client, db, w, chat, monkeypatch):
    install(client, w, builtin_key="skill_swap")
    real = chat.send_channel_message
    monkeypatch.setattr(chat, "send_channel_message", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    db.commit()
    say(db, w, w.b, "/swap list")
    assert posts(chat, w) == []
    monkeypatch.setattr(chat, "send_channel_message", real)
    from datetime import timedelta

    from agora.core.ids import utcnow
    for m in (2, 4):
        sideeffects.run_pending(db, utcnow() + timedelta(minutes=m))
        db.commit()
    assert len(posts(chat, w)) == 1


def test_agents_and_strangers(client, db, w, make_user, server):
    bot = register(client, w.a)
    agent = make_user("AI", is_agent=True, owner_user_id=w.a.id)
    core.add_member(db, w.g.id, agent.id, role="admin")
    db.commit()
    assert client.post(f"/v1/bots/groups/{w.g.id}", json={"bot_id": bot["id"]}, headers=auth(agent)).status_code == 403
    install(client, w, bot["id"])
    assert _patch(client, w, bot["id"], {"receive_all": True}, by=agent).status_code == 403
    for path in ("groups/" + w.g.id, bot["id"]):
        assert client.get(f"/v1/bots/{path}", headers=auth(w.c)).status_code in (403, 404)
    say(db, w, w.c, "@helper hi")
    say(db, w, agent, "@helper hi")
    assert server.sent == []
