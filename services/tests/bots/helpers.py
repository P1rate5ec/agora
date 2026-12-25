"""Shared pieces of the bot tests: a small group, a fake bot server and one registered, installed bot."""
from __future__ import annotations

import itertools
import json
from types import SimpleNamespace

from agora.core import events
from agora.core import groups as core
from agora.modules.bots.models import Bot, BotDelivery
from agora.modules.bots.webhook import Result
from tests.conftest import auth

URL = "https://bots.example.org/hook"
DOWN = Result(False, 503, problem="http", retry=True)
_ids = itertools.count(1)


def make_world(db, make_user, policy="post"):
    a, b, c = make_user("Ada"), make_user("Bo"), make_user("Cy")
    g = core.create_group(db, "Stats club", a.id, [b.id], "Bayesian methods", ai_policy=policy)
    db.commit()
    db.refresh(g)
    return SimpleNamespace(a=a, b=b, c=c, g=g)


def register(client, user, **kw):
    r = client.post("/v1/bots", json={"name": "Helper", "webhook_url": URL, "commands": ["help"], **kw}, headers=auth(user))
    assert r.status_code == 201, r.text
    return r.json()


def install(client, w, bot_id=None, by=None, **kw):
    body = {"bot_id": bot_id, **kw} if bot_id else kw
    r = client.post(f"/v1/bots/groups/{w.g.id}", json=body, headers=auth(by or w.a))
    assert r.status_code == 201, r.text
    return r.json()


def say(db, w, user, text, topic="chat", group=None, mid=None):
    g = group or w.g
    events.publish(db, "chat.message", {"message_id": mid or f"h{next(_ids)}", "user_id": user.id,
                                         "channel_id": g.zulip_channel_id, "topic": topic, "text": text})
    db.commit()


def say_dm(db, user, cid, text):
    events.publish(db, "chat.message", {"message_id": f"h{next(_ids)}", "user_id": user.id, "group_id": None,
                                         "channel_id": None, "conversation_id": cid, "is_dm": True, "topic": None,
                                         "text": text})
    db.commit()


def posts(chat, w):
    return [m["content"] for m in chat.messages.get(w.g.zulip_channel_id, [])]


def dm_texts(chat, user):
    return [m["content"] for cid, ch in chat.channels.items() if ch.get("kind") == "dm" and user.zulip_user_id in ch["members"]
            for m in chat.messages.get(cid, [])]


def sent_text(hook, i=-1):
    return json.loads(hook.sent[i][1])["message"]["text"]


def rows(db):
    db.expire_all()
    return db.query(BotDelivery).order_by(BotDelivery.created_at).all()


def bot_row(db, bot_id):
    db.expire_all()
    return db.get(Bot, bot_id)
