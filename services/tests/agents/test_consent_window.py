"""The AI reading window when a policy change was missed (the module was switched off): closed by default."""
from __future__ import annotations

import time

from agora.core import events
from agora.core.models import Group
from agora.modules.agents import consent
from agora.modules.agents.models import GroupAiWindow
from tests.agents.chat_helpers import post
from tests.agents.world import group, opt_in


def _kept(db, g, chat):
    return [m["content"] for m in consent.read_chat(db, db.get(Group, g.id))]


def test_no_recorded_window_means_nothing_older_than_now(db, make_user, chat):
    a = make_user("Ann")
    g = group(db, a, policy="humans_only")
    opt_in(db, a)
    post(chat, g.zulip_channel_id, "t", a, "PRIVATE", ts=time.time() - 60)
    g.ai_policy = "read"  # switched while the module was off: no event reached it
    db.query(GroupAiWindow).delete()
    db.commit()
    assert _kept(db, g, chat) == []
    post(chat, g.zulip_channel_id, "t", a, "later", ts=time.time() + 1)
    assert _kept(db, g, chat) == ["later"]


def test_a_missed_switch_to_humans_only_closes_at_the_next_look(db, make_user, chat):
    a = make_user("Ann")
    g = group(db, a)
    opt_in(db, a)
    g.ai_policy = "humans_only"
    db.commit()
    assert _kept(db, g, chat) == []
    post(chat, g.zulip_channel_id, "t", a, "PRIVATE", ts=time.time() - 1)
    g.ai_policy = "post"
    db.commit()
    assert _kept(db, g, chat) == []


def test_a_group_that_allows_ai_from_the_start_is_readable_from_the_start(db, make_user, chat):
    a = make_user("Ann")
    g = group(db, a)
    opt_in(db, a)
    post(chat, g.zulip_channel_id, "t", a, "first")
    assert _kept(db, g, chat) == ["first"]
    assert db.query(GroupAiWindow).filter_by(group_id=g.id).one().ai_since is not None


def test_policy_change_is_recorded_while_the_module_is_off_without_a_notice(db, make_user, monkeypatch):
    from agora.core import release
    from agora.modules.agents import handlers
    from agora.modules.notifications.models import NotificationItem

    a = make_user("Ann")
    g = group(db, a, policy="humans_only")
    monkeypatch.setattr(release, "is_running", lambda m: m != "agents")
    g.ai_policy = "read"
    handlers.on_ai_policy_changed(db, {"group_id": g.id, "ai_policy": "read"})
    assert db.query(GroupAiWindow).filter_by(group_id=g.id).one().ai_since is not None
    assert db.query(NotificationItem).filter_by(kind="group.ai_policy").count() == 0


def test_archived_group_is_not_read(db, make_user, chat):
    a = make_user("Ann")
    g = group(db, a, with_assistant=True)
    opt_in(db, a)
    post(chat, g.zulip_channel_id, "t", a, "x")
    g.status = "archived"
    db.commit()
    assert _kept(db, g, chat) == []
    n = len(chat.calls)
    events.publish(db, "chat.message", {"user_id": a.id, "group_id": g.id, "topic": "t", "text": "@ai hi"})
    assert len(chat.calls) == n
