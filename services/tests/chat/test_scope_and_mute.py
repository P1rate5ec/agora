"""Previews only for conversations the member is in (even if the engine answers more), and the `muted` flag."""
from __future__ import annotations

from agora.core.groups import create_group
from agora.core.sideeffects import drain as drain_side_effects
from agora.modules.moderation import safety
from tests.conftest import auth


def test_previews_only_for_the_members_own_conversations_even_if_the_engine_says_more(client, db, make_user, chat,
                                                                                         monkeypatch):
    ann, bo, cy = make_user("Ann"), make_user("Bo"), make_user("Cy")
    g = create_group(db, "Bo's lab", bo.id, [])
    drain_side_effects(db)  # the channel is made after commit (Kimi M5)
    db.commit()
    chat.send_as_user(bo.zulip_user_id, g.zulip_channel_id, "secret plan", topic="t")
    dm = chat.open_dm([bo.zulip_user_id, cy.zulip_user_id], "between Bo and Cy")
    real = chat.recent_conversations

    def leaky(zid, channel_ids, per_conversation=50, dm_window=300):  # a misbehaving engine: everyone's conversations
        out = real(bo.zulip_user_id, [g.zulip_channel_id], per_conversation, dm_window)
        return {"scope": "bridge", "conversations": out["conversations"]}

    monkeypatch.setattr(chat, "recent_conversations", leaky)
    body = client.get("/v1/chat/conversations", headers=auth(ann)).json()
    assert body["conversations"] == []
    assert "secret plan" not in str(body) and "between Bo and Cy" not in str(body) and dm not in str(body)


def test_muted_flag(client, db, make_user, chat):
    ann, bo = make_user("Ann"), make_user("Bo")
    g = create_group(db, "Lab", ann.id, [bo.id])
    drain_side_effects(db)  # the channel is made after commit (Kimi M5)
    db.commit()
    dm = chat.open_dm([ann.zulip_user_id, bo.zulip_user_id], "hi")
    convs = {c["conversation_id"]: c for c in client.get("/v1/chat/conversations", headers=auth(ann)).json()["conversations"]}
    assert convs[dm]["muted"] is False and convs[g.zulip_channel_id]["muted"] is False
    safety.mute(db, ann.id, bo.id)
    db.commit()
    convs = {c["conversation_id"]: c for c in client.get("/v1/chat/conversations", headers=auth(ann)).json()["conversations"]}
    assert convs[dm]["muted"] is True and convs[g.zulip_channel_id]["muted"] is False
    other = client.get("/v1/chat/conversations", headers=auth(bo)).json()["conversations"]
    assert all(c["muted"] is False for c in other)  # Bo is never told
