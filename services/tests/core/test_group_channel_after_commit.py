"""Kimi M5: a group's chat channel is created only after the creating transaction commits, exactly once, and the
create is retried and idempotent."""
from __future__ import annotations

from sqlalchemy import select

from agora.core import groups, sideeffects
from agora.core.models import Group
from agora.core.sideeffects import SideEffect
from tests.conftest import auth


def _creates(chat) -> int:
    return len(chat.called("create_private_channel"))


def test_rollback_leaves_no_engine_channel_and_no_queued_create(db, make_user, chat):
    a = make_user("Ann")
    g = groups.create_group(db, "Reading club", a.id)
    gid = g.id
    assert g.zulip_channel_id is None and _creates(chat) == 0  # nothing reached the engine inside the transaction
    db.rollback()
    assert _creates(chat) == 0
    assert db.get(Group, gid) is None
    assert db.scalars(select(SideEffect).where(SideEffect.key == groups.channel_key(gid))).first() is None


def test_commit_creates_exactly_one_channel_with_the_members(db, make_user, chat):
    a, b = make_user("Ann"), make_user("Ben")
    g = groups.create_group(db, "Reading club", a.id, [b.id], description="papers")
    db.commit()  # the after-commit hook runs the queued create
    db.refresh(g)
    assert g.zulip_channel_id and _creates(chat) == 1
    assert sorted(chat.channels[g.zulip_channel_id]["members"]) == sorted([a.zulip_user_id, b.zulip_user_id])
    assert not groups.channel_pending(db, g.id)


def test_replay_and_crash_recovery_are_idempotent(db, make_user, chat):
    a = make_user("Ann")
    g = groups.create_group(db, "Reading club", a.id)
    gid = g.id
    # a crash after the engine made the channel but before the id was saved: the engine already has it
    chat.ensure_private_channel("Reading club", [a.zulip_user_id], "", idem_key=groups._channel_idem_key(gid))
    sideeffects.drain(db)
    cid = db.get(Group, gid).zulip_channel_id
    assert cid and _creates(chat) == 1  # the retry found the earlier channel instead of making a second one
    row = db.scalars(select(SideEffect).where(SideEffect.key == groups.channel_key(gid))).one()
    row.status = "pending"  # an operator replay, or a second worker picking the row up
    sideeffects.drain(db)
    assert groups.ensure_group_channel(db, gid) == cid and _creates(chat) == 1


def test_engine_failure_leaves_the_group_pending_then_a_retry_makes_it(db, make_user, chat, monkeypatch):
    a = make_user("Ann")
    real = chat.create_private_channel

    def down(*args, **kw):
        raise RuntimeError("engine down")

    monkeypatch.setattr(chat, "create_private_channel", down)
    g = groups.create_group(db, "Reading club", a.id)
    groups.post_to_group(db, g.id, "Welcome to the club", topic="hello")  # queued behind the channel
    db.commit()
    db.refresh(g)
    assert g.zulip_channel_id is None and groups.channel_pending(db, g.id)
    late = make_user("Late")
    groups.add_member(db, g.id, late.id)  # joins while the channel is pending
    monkeypatch.setattr(chat, "create_private_channel", real)
    sideeffects.drain(db)
    db.refresh(g)
    assert g.zulip_channel_id and _creates(chat) == 1
    assert late.zulip_user_id in chat.channels[g.zulip_channel_id]["members"]  # members as of when it ran
    posts = chat.called("send_channel_message")
    assert len(posts) == 1 and posts[0][0][2] == "Welcome to the club"
    rows = db.scalars(select(SideEffect).where(SideEffect.kind == groups.CHAT_POST)).all()
    assert [r.payload for r in rows] == [{}]  # the message text is not kept once sent


def test_http_create_answers_pending_then_the_channel_is_ready(client, make_user, chat):
    a = make_user("Ann")
    r = client.post("/v1/groups", json={"name": "Reading club"}, headers=auth(a))
    assert r.status_code in (200, 201), r.text
    gid = r.json()["id"]
    assert _creates(chat) == 1  # made after the route's commit
    assert client.get(f"/v1/groups/{gid}", headers=auth(a)).json()["chat_channel_id"]


def test_is_isolated_is_public():
    sideeffects.handler("test.iso_kind", isolated=True)(lambda db, p: None)
    try:
        assert sideeffects.is_isolated("test.iso_kind") and not sideeffects.is_isolated(groups.CHAT_CREATE)
    finally:
        sideeffects._handlers.pop("test.iso_kind", None)
        sideeffects._isolated.discard("test.iso_kind")


def test_post_from_a_session_that_loaded_the_group_before_the_channel_was_made(db, make_user, chat):
    a = make_user("Ann")
    g = groups.create_group(db, "Reading club", a.id)
    db.commit()  # the channel is made in the after-commit session; `g` here still says None
    groups.post_to_group(db, g.id, "hello", topic="t")
    assert [c[0][2] for c in chat.called("send_channel_message")] == ["hello"]
