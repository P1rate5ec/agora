"""The delivery outbox: after the commit, signed, retried with growing waits, logged without content."""
import json
from datetime import timedelta

import pytest

from agora.core import events
from agora.core.ids import utcnow
from agora.core.sideeffects import SideEffect
from agora.modules.bots import deliveries, webhook
from agora.modules.bots.models import BotDelivery
from agora.modules.bots.webhook import Result
from tests.bots.helpers import DOWN, URL, bot_row, dm_texts, install, posts, register, rows, say, say_dm
from tests.conftest import auth


@pytest.fixture
def bot(client, w, chat):
    b = register(client, w.b)
    install(client, w, b["id"])
    return b


def _retry(db, minutes):
    out = deliveries.retry_due(db, utcnow() + timedelta(minutes=minutes))
    db.commit()
    return out


def test_nothing_leaves_before_the_commit_and_nothing_after_a_rollback(db, w, bot, server):
    db.expire_all()
    events.publish(db, "chat.message", {"message_id": "x1", "user_id": w.a.id, "channel_id": w.g.zulip_channel_id,
                                         "topic": "t", "text": "@helper hi"})
    db.flush()
    assert server.sent == []
    db.rollback()
    assert server.sent == [] and rows(db) == []


def test_request_is_signed_and_names_the_delivery(db, w, bot, server, chat):
    say(db, w, w.a, "/help with priors", topic="stats")
    url, body, h = server.sent[0]
    d = json.loads(body)
    assert url == URL and webhook.verify(bot["webhook_secret"], h["X-Agora-Timestamp"], body, h["X-Agora-Signature"])
    assert h["X-Agora-Delivery"] == d["delivery_id"] == rows(db)[0].id and h["X-Agora-Attempt"] == "1"
    assert (d["command"], d["args"], d["message"]["topic"]) == ("help", "with priors", "stats")
    assert abs(int(h["X-Agora-Timestamp"]) - utcnow().timestamp()) < 60
    assert not webhook.verify("other", h["X-Agora-Timestamp"], body, h["X-Agora-Signature"])
    assert not webhook.verify(bot["webhook_secret"], "1", body, h["X-Agora-Signature"])
    assert posts(chat, w) == ["[Third-party bot: Helper] hi"]


def test_the_bot_never_learns_agora_ids_of_people(client, db, w, bot, server):
    other = register(client, w.b, name="Second", commands=["two"])
    install(client, w, other["id"])
    say(db, w, w.a, "/help")
    say(db, w, w.a, "/help")
    say(db, w, w.a, "/two")
    ids = [json.loads(b)["message"]["sender"]["id"] for _u, b, _h in server.sent]
    assert ids[0] == ids[1] != ids[2]
    assert all(w.a.id not in b.decode() for _u, b, _h in server.sent)


def test_retry_with_backoff_then_success(client, db, w, bot, server, chat):
    server.results = [DOWN, Result(False, problem="timeout", retry=True)]
    say(db, w, w.a, "@helper hi")
    row = rows(db)[0]
    assert (row.status, row.attempts, row.http_status, row.problem) == ("waiting", 1, 503, "http")
    assert _retry(db, 0.5) == {}  # not due yet
    assert _retry(db, 1.5) == {"waiting": 1}
    assert _retry(db, 3) == {}
    assert _retry(db, 8) == {"delivered": 1}
    assert [h["X-Agora-Attempt"] for _u, _b, h in server.sent] == ["1", "2", "3"]
    assert len({h["X-Agora-Delivery"] for _u, _b, h in server.sent}) == 1 and len({b for _u, b, _h in server.sent}) == 1
    assert posts(chat, w)[-1] == "[Third-party bot: Helper] hi"
    assert bot_row(db, bot["id"]).failure_streak == 0


def test_gives_up_after_the_last_wait(db, w, bot, server):
    server.results = [DOWN] * 9
    say(db, w, w.a, "@helper hi")
    for m in (2, 8, 24, 45):
        _retry(db, m)
    row = rows(db)[0]
    assert (row.status, row.attempts, len(server.sent)) == ("failed", 4, 4)
    assert row.payload_enc is None and row.user_id is None and row.finished_at


@pytest.mark.parametrize("res,problem", [(Result(False, 404, problem="http"), "http"),
                                         (Result(False, 302, problem="redirect"), "redirect")])
def test_a_clear_refusal_is_not_repeated(db, w, bot, server, res, problem):
    server.results = [res]
    say(db, w, w.a, "@helper hi")
    row = rows(db)[0]
    assert (row.status, row.problem, row.attempts) == ("failed", problem, 1)


def test_person_who_wrote_hears_that_the_bot_did_not_answer(client, db, w, bot, server, chat):
    server.results = [DOWN, DOWN]
    say(db, w, w.a, "@helper hi")
    assert posts(chat, w) == ["[Agora] Helper did not answer. Agora will try again for a short while."]
    say(db, w, w.a, "@helper hi again")
    assert len(posts(chat, w)) == 1  # one notice for a bot that is down, not one per message
    cid = client.post(f"/v1/bots/{bot['id']}/dm", headers=auth(w.a)).json()["conversation_id"]
    server.results = [DOWN]
    say_dm(db, w.a, cid, "hello?")
    assert "did not answer" in dm_texts(chat, w.a)[-1]


def test_a_dead_bot_is_only_tried_by_the_job_and_its_owner_is_told(db, w, bot, server):
    from agora.modules.notifications.models import NotificationItem

    server.results = [DOWN] * 50
    for i in range(6):
        say(db, w, w.a, f"@helper {i}")
    assert len(server.sent) == deliveries.FAILING_AFTER  # chat no longer waits for it
    _retry(db, 2)
    assert len(server.sent) == deliveries.FAILING_AFTER + 1  # one attempt per bot and run
    _retry(db, 3)
    assert db.query(NotificationItem).filter_by(user_id=w.b.id, kind="bots.failing").count() == 1


def test_old_messages_are_never_sent_late(db, w, bot, server):
    server.results = [DOWN]
    say(db, w, w.a, "@helper hi")
    _retry(db, 90)
    assert len(server.sent) == 1 and rows(db)[0].status == "expired" and rows(db)[0].payload_enc is None


def test_same_chat_message_is_delivered_once(db, w, bot, server):
    say(db, w, w.a, "@helper hi", mid="same")
    say(db, w, w.a, "@helper hi", mid="same")
    assert len(server.sent) == 1


def test_an_attempt_is_claimed_by_one_worker(db, w, bot, server):
    server.results = [DOWN]
    say(db, w, w.a, "@helper hi")
    later = utcnow() + timedelta(minutes=2)
    rid = rows(db)[0].id
    assert deliveries._claim(db, rid, later) is not None
    assert deliveries._claim(db, rid, later) is None  # leased
    assert deliveries.attempt(db, rid, later) == "busy"


def test_log_has_no_content_and_belongs_to_the_owner(client, db, w, bot, server):
    server.results = [DOWN]
    say(db, w, w.a, "@helper the unpublished result is 42")
    say(db, w, w.a, "/help")
    waiting = db.query(BotDelivery).filter_by(status="waiting").one()
    assert "unpublished" not in waiting.payload_enc  # encrypted while it waits
    assert "unpublished" not in json.dumps([s.payload for s in db.query(SideEffect)])
    log = client.get(f"/v1/bots/{bot['id']}/deliveries", headers=auth(w.b)).json()
    assert [x["status_label"] for x in log] == ["Delivered", "Waiting"]
    assert log[1]["problem"] == "Your server answered with an error." and log[1]["next_attempt_at"]
    text = json.dumps(log)
    assert "unpublished" not in text and w.a.id not in text and w.g.id not in text and "Ada" not in text
    for other in (w.a, w.c):
        assert client.get(f"/v1/bots/{bot['id']}/deliveries", headers=auth(other)).status_code == 404
    one = client.get(f"/v1/bots/{bot['id']}/deliveries/{log[0]['id']}", headers=auth(w.b)).json()
    assert one == log[0]
    assert client.get(f"/v1/bots/{bot['id']}/deliveries/nope", headers=auth(w.b)).status_code == 404


def test_chat_outbox_rows_do_not_keep_text(db, w, bot, server, chat):
    server.reply = {"reply": "a very specific answer"}
    say(db, w, w.a, "@helper hi")
    assert posts(chat, w)[-1].endswith("a very specific answer")
    assert "specific" not in json.dumps([s.payload for s in db.query(SideEffect)])
    assert all(s.payload == {} for s in db.query(SideEffect).filter_by(kind="bots.post"))


def test_test_delivery(client, db, w, bot, server, chat):
    r = client.post(f"/v1/bots/{bot['id']}/test", headers=auth(w.b))
    assert r.status_code == 202 and r.json()["status"] == "waiting"
    d = client.get(f"/v1/bots/{bot['id']}/deliveries/{r.json()['id']}", headers=auth(w.b)).json()
    assert (d["status"], d["trigger_label"], d["reply"]) == ("delivered", "Test", "received")
    body = json.loads(server.sent[0][1])
    assert body["test"] is True and body["message"]["sender"]["display_name"] == "Agora test"
    assert posts(chat, w) == []  # the answer to a test is never posted
    codes = [client.post(f"/v1/bots/{bot['id']}/test", headers=auth(w.b)).status_code for _ in range(5)]
    assert codes == [202] * 4 + [429]
    assert client.post(f"/v1/bots/{bot['id']}/test", headers=auth(w.a)).status_code == 404
    client.patch(f"/v1/bots/{bot['id']}", json={"status": "disabled"}, headers=auth(w.b))
    assert client.post(f"/v1/bots/{bot['id']}/test", headers=auth(w.b)).status_code == 409


def test_test_delivery_respects_the_operator_switch(client, bot, w, server, monkeypatch):
    monkeypatch.setenv("AGORA_KILL_SWITCHES", "agents")
    assert client.post(f"/v1/bots/{bot['id']}/test", headers=auth(w.b)).status_code == 503
    assert server.sent == []


def test_secret_rotation_keeps_both_valid_for_a_while(client, db, w, bot, server):
    old = bot["webhook_secret"]
    r = client.post(f"/v1/bots/{bot['id']}/rotate-secret", json={"overlap_hours": 2}, headers=auth(w.b)).json()
    assert r["old_secret_valid_until"] and r["webhook_secret"] != old
    say(db, w, w.a, "@helper hi")
    _u, body, h = server.sent[-1]
    for s in (old, r["webhook_secret"]):
        assert webhook.verify(s, h["X-Agora-Timestamp"], body, h["X-Agora-Signature"])
    b = bot_row(db, bot["id"])
    b.webhook_secret_prev_until = utcnow() - timedelta(seconds=1)
    db.commit()
    say(db, w, w.a, "@helper hi")
    _u, body, h = server.sent[-1]
    assert "," not in h["X-Agora-Signature"]
    assert not webhook.verify(old, h["X-Agora-Timestamp"], body, h["X-Agora-Signature"])
    now = client.post(f"/v1/bots/{bot['id']}/rotate-secret", json={"overlap_hours": 0}, headers=auth(w.b)).json()
    assert now["old_secret_valid_until"] is None
    assert client.post(f"/v1/bots/{bot['id']}/rotate-secret", headers=auth(w.b)).json()["old_secret_valid_until"]
    assert client.post(f"/v1/bots/{bot['id']}/rotate-secret", json={"overlap_hours": 1000}, headers=auth(w.b)).status_code == 422


def test_unreadable_secret_fails_in_plain_words(client, db, w, bot, server):
    bot_row(db, bot["id"]).webhook_secret_enc = "enc:v1:garbage"
    db.commit()
    say(db, w, w.a, "@helper hi")
    assert server.sent == []
    log = client.get(f"/v1/bots/{bot['id']}/deliveries", headers=auth(w.b)).json()
    assert "Create a new one" in log[0]["problem"]


def test_secrets_sealed_before_the_current_key_still_open():
    from agora.modules.bots import crypto

    old = crypto._legacy().encrypt(b"s3cret").decode()
    assert crypto.decrypt(old) == "s3cret" and crypto.encrypt("x").startswith("enc:v1:")


@pytest.mark.parametrize("reply,posted", [
    ({"reply": "@**all** look at @**Ada** and @*admins*"}, "[Third-party bot: Helper] @\u200b**all** look at @\u200b**Ada** and @\u200b*admins*"),
    ({"reply": ["not", "text"]}, None), ({"reply": "   "}, None), ({}, None), (None, None)])
def test_replies_cannot_ping_people(db, w, bot, server, chat, reply, posted):
    server.reply = reply
    say(db, w, w.a, "@helper hi")
    assert posts(chat, w) == ([posted] if posted else [])


def test_reply_is_not_posted_where_bots_may_only_listen(client, db, w, bot, server, chat):
    from agora.core import groups as core

    core.get_group(db, w.g.id).ai_policy = "read"
    db.commit()
    say(db, w, w.a, "@helper hi")
    assert posts(chat, w) == []
    log = client.get(f"/v1/bots/{bot['id']}/deliveries", headers=auth(w.b)).json()[0]
    assert (log["status"], log["reply"]) == ("delivered", "not_posted") and "does not let bots post" in log["problem"]


def test_purge(db, w, bot, server):
    say(db, w, w.a, "@helper hi")
    server.results = [DOWN]
    say(db, w, w.a, "@helper hi")
    assert deliveries.purge(db, utcnow() + timedelta(hours=2)) == {"expired": 1, "deleted": 0, "counters": 2}
    assert deliveries.purge(db, utcnow() + timedelta(days=15))["deleted"] == 2


def test_jobs_run_in_the_worker(db, w, bot, server, monkeypatch):
    from agora import jobs, worker

    server.results = [DOWN]
    say(db, w, w.a, "@helper hi")
    names = {"bots.retry_deliveries", "bots.purge", "bots.run_due_ticks"}
    mine = [j for j in jobs.all_jobs() if j.name in names]
    assert {j.name for j in mine} == names and all(j.available for j in mine)
    worker.run_pass(jobs=mine, now=utcnow() + timedelta(minutes=2))
    assert len(server.sent) == 2 and rows(db)[0].status == "delivered"
