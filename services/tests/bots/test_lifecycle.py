"""A third-party bot stops, everywhere and for good, with the person who runs it, the group's rules or its deletion."""
import pytest

from agora.core import groups as core
from agora.core.models import User
from agora.modules.account import lifecycle as account_lifecycle
from agora.modules.account import service as account
from agora.modules.bots import api, deliveries
from agora.modules.bots.models import Bot, BotDelivery, BotDm, BotInstall, BotShare, SkillEntry, SkillSwap
from agora.modules.groups import service as groups
from tests.bots.helpers import DOWN, URL, bot_row, dm_texts, install, posts, register, rows, say, say_dm
from tests.conftest import auth


def _setup(client, db, w, chat, **kw):
    """Bo runs a bot; Ada added it to the group and lets it get her ordinary messages."""
    bot = register(client, w.b, **kw)
    install(client, w, bot["id"], config={"receive_all": True})
    client.post(f"/v1/bots/groups/{w.g.id}/{bot['id']}/sharing", json={"allow": True}, headers=auth(w.a))
    db.expire_all()
    return bot["id"]


def _in_channel(chat, w, db, bot_id):
    return bot_row(db, bot_id).zulip_bot_user_id in chat.channels[w.g.zulip_channel_id]["members"]


def _nothing_arrives(db, w, server, bot_id):
    n = len(server.sent)
    say(db, w, w.a, "ordinary words")
    say(db, w, w.a, "@helper are you there")
    say(db, w, w.a, "/help")
    assert len(server.sent) == n


END = {
    "deactivated": lambda db, u: account_lifecycle.deactivate(db, u.id),
    "banned": lambda db, u: account.ban(db, u.id, "spam", None),
    "deleted": lambda db, u: account.delete_account(db, u.id),
}


@pytest.mark.parametrize("public", [True, False])
@pytest.mark.parametrize("how", sorted(END))
def test_owner_gone_means_no_deliveries_and_no_installs(client, db, w, chat, server, how, public):
    bot_id = _setup(client, db, w, chat, is_public=public)
    say(db, w, w.a, "hello all")
    assert len(server.sent) == 1 and _in_channel(chat, w, db, bot_id)
    END[how](db, db.get(User, w.b.id))
    db.commit()
    _nothing_arrives(db, w, server, bot_id)
    assert db.query(BotInstall).filter_by(bot_id=bot_id).count() == 0
    assert not _in_channel(chat, w, db, bot_id)
    assert client.get("/v1/bots/directory", headers=auth(w.a)).json()[-1]["id"] != bot_id
    r = client.post(f"/v1/bots/groups/{w.g.id}", json={"bot_id": bot_id}, headers=auth(w.a))
    assert r.status_code == 404
    assert client.post(f"/v1/bots/{bot_id}/dm", headers=auth(w.a)).status_code == 404


def test_owner_gone_is_checked_on_every_message_even_if_no_event_arrived(client, db, w, chat, server):
    bot_id = _setup(client, db, w, chat, is_public=True)
    db.get(User, w.b.id).status = "banned"  # no event at all
    db.commit()
    _nothing_arrives(db, w, server, bot_id)


def test_ban_stops_the_bot_and_unban_lets_the_owner_turn_it_on_again(client, db, w, chat, server):
    bot_id = _setup(client, db, w, chat)
    account.ban(db, w.b.id, "spam", None)
    db.commit()
    assert bot_row(db, bot_id).status == "suspended"
    account.unban(db, w.b.id, None)
    db.commit()
    assert bot_row(db, bot_id).status == "disabled"
    r = client.patch(f"/v1/bots/{bot_id}", json={"status": "active"}, headers=auth(w.b))
    assert r.status_code == 200 and r.json()["status"] == "active" and r.json()["groups_count"] == 0


def test_deactivated_owner_comes_back_and_turns_it_on(client, db, w, chat, server):
    bot_id = _setup(client, db, w, chat)
    account_lifecycle.deactivate(db, w.b.id)
    db.commit()
    account_lifecycle.reactivate(db, w.b.id)
    db.commit()
    mine = client.get("/v1/bots/mine", headers=auth(w.b)).json()[0]
    assert (mine["status"], mine["can_enable"], mine["groups_count"]) == ("disabled", True, 0)
    assert "deactivated" in mine["status_reason"]
    assert client.patch(f"/v1/bots/{bot_id}", json={"status": "active"}, headers=auth(w.b)).json()["status"] == "active"


def test_private_bot_leaves_with_its_owner_public_bot_stays(client, db, w, chat, server):
    _setup(client, db, w, chat)
    public = register(client, w.b, name="Open helper", commands=["open"], is_public=True)["id"]
    install(client, w, public)
    core.remove_member(db, w.g.id, w.b.id)
    db.commit()
    say(db, w, w.a, "@helper hi")
    assert server.sent == []
    assert [i.bot_id for i in db.query(BotInstall)] == [public]
    say(db, w, w.a, "/open the box")
    assert len(server.sent) == 1


def test_deleted_bot_is_final_and_frees_name_and_slot(client, db, w, chat, server):
    bot_id = _setup(client, db, w, chat)
    zid = bot_row(db, bot_id).zulip_bot_user_id
    r = client.delete(f"/v1/bots/{bot_id}", headers=auth(w.b))
    assert r.json() == {"status": "deleted", "removed_from_groups": 1}
    _nothing_arrives(db, w, server, bot_id)
    assert client.patch(f"/v1/bots/{bot_id}", json={"status": "active"}, headers=auth(w.b)).status_code == 404
    assert client.post(f"/v1/bots/{bot_id}/rotate-secret", headers=auth(w.b)).status_code == 404
    assert client.get("/v1/bots/mine", headers=auth(w.b)).json() == []
    b = bot_row(db, bot_id)
    assert (b.webhook_url, b.webhook_secret_enc, b.api_key_enc) == (None, None, None)
    assert ("deactivate_user", (zid,), {}) in chat.calls
    assert db.query(BotDelivery).count() == 0
    assert register(client, w.b)["handle"] == "helper"  # the name is free again


def test_limit_counts_bots_that_are_off(client, db, w, chat):
    ids = [register(client, w.b, name=f"Helper {i}", commands=[])["id"] for i in range(5)]
    client.patch(f"/v1/bots/{ids[0]}", json={"status": "disabled"}, headers=auth(w.b))
    r = client.post("/v1/bots", json={"name": "Sixth", "webhook_url": URL}, headers=auth(w.b))
    assert r.status_code == 409
    client.delete(f"/v1/bots/{ids[0]}", headers=auth(w.b))
    assert client.post("/v1/bots", json={"name": "Sixth", "webhook_url": URL}, headers=auth(w.b)).status_code == 201


def test_turned_off_bot_leaves_its_groups(client, db, w, chat, server):
    bot_id = _setup(client, db, w, chat)
    r = client.patch(f"/v1/bots/{bot_id}", json={"status": "disabled"}, headers=auth(w.b)).json()
    assert (r["status"], r["removed_from_groups"]) == ("disabled", 1)
    client.patch(f"/v1/bots/{bot_id}", json={"status": "active"}, headers=auth(w.b))
    _nothing_arrives(db, w, server, bot_id)  # it is on again, but a group admin has to add it again


def test_humans_only_group_sends_third_party_bots_nothing(client, db, w, chat, server):
    bot_id = _setup(client, db, w, chat)
    cid = client.post(f"/v1/bots/{bot_id}/dm", headers=auth(w.a)).json()["conversation_id"]
    groups.set_ai_policy(db, core.get_group(db, w.g.id), "humans_only")
    db.commit()
    _nothing_arrives(db, w, server, bot_id)
    say_dm(db, w.a, cid, "hello")  # a private bot reached only through this group is not reachable any more either
    assert server.sent == []
    assert not _in_channel(chat, w, db, bot_id)
    row = client.get(f"/v1/bots/groups/{w.g.id}", headers=auth(w.a)).json()[0]
    assert "humans only" in row["paused"]
    db.expire_all()
    groups.set_ai_policy(db, core.get_group(db, w.g.id), "post")
    db.commit()
    assert _in_channel(chat, w, db, bot_id)
    say(db, w, w.a, "@helper back?")
    assert len(server.sent) == 1


@pytest.mark.parametrize("change", ["policy", "uninstall", "off", "archive", "owner", "sender_left", "blocked"])
def test_waiting_delivery_is_dropped_when_the_rules_change(client, db, w, chat, server, change, monkeypatch):
    bot_id = _setup(client, db, w, chat)
    server.results = [DOWN]
    say(db, w, w.a, "@helper secret plan")
    assert rows(db)[0].status == "waiting"
    if change == "policy":
        core.get_group(db, w.g.id).ai_policy = "humans_only"
    elif change == "uninstall":
        client.delete(f"/v1/bots/groups/{w.g.id}/{bot_id}", headers=auth(w.a))
    elif change == "off":
        client.patch(f"/v1/bots/{bot_id}", json={"status": "disabled"}, headers=auth(w.b))
    elif change == "archive":
        core.get_group(db, w.g.id).status = "archived"
    elif change == "owner":
        db.get(User, w.b.id).status = "deactivated"
    elif change == "sender_left":
        db.expire_all()
        g2 = core.membership(db, w.g.id, w.a.id)
        g2.left_at = g2.joined_at
    else:
        import agora.modules.moderation.api as mod
        monkeypatch.setattr(mod, "is_blocked", lambda _db, x, y: {x, y} == {w.a.id, w.b.id})
    db.commit()
    from datetime import timedelta

    from agora.core.ids import utcnow
    db.expire_all()
    deliveries.retry_due(db, utcnow() + timedelta(minutes=2))
    db.commit()
    assert len(server.sent) == 1  # only the first attempt, from before the change
    row = rows(db)[0]
    assert (row.status, row.payload_enc, row.user_id) == ("cancelled", None, None)


def test_making_a_bot_private_removes_it_from_groups_its_owner_is_not_in(client, db, w, chat, server):
    bot_id = register(client, w.c, is_public=True)["id"]  # Cy is not in the group
    install(client, w, bot_id)
    r = client.patch(f"/v1/bots/{bot_id}", json={"is_public": False}, headers=auth(w.c)).json()
    assert (r["is_public"], r["removed_from_groups"]) == (False, 1)
    _nothing_arrives(db, w, server, bot_id)


def test_member_who_leaves_takes_their_entries_along(client, db, w, chat, server):
    bot_id = _setup(client, db, w, chat)
    install(client, w, builtin_key="skill_swap")
    say(db, w, w.b, "/swap offer Python")
    say(db, w, w.a, "/swap want python")
    say(db, w, w.a, "/swap match")
    assert db.query(SkillSwap).count() == 1
    core.add_member(db, w.g.id, w.c.id, role="admin")
    core.remove_member(db, w.g.id, w.a.id)
    db.commit()
    assert db.query(SkillEntry).filter_by(user_id=w.a.id).count() == 0
    assert db.query(SkillSwap).count() == 0
    assert db.query(BotShare).filter_by(bot_id=bot_id).count() == 0


def test_export_and_erasure(client, db, w, chat, server):
    bot_id = _setup(client, db, w, chat)
    for key in ("skill_swap", "reading_group"):
        install(client, w, builtin_key=key)
    client.post(f"/v1/bots/{bot_id}/dm", headers=auth(w.a))
    say(db, w, w.b, "/swap offer Python")
    say(db, w, w.a, "/swap want python")
    say(db, w, w.a, "/swap match")
    s = db.query(SkillSwap).one()
    say(db, w, w.a, f"/swap done {s.id[-6:]}")
    say(db, w, w.a, "/rg propose Priors")
    say(db, w, w.a, "/rg vote 1")
    data = api.export_user_data(db, w.a.id)
    assert data["bots_i_added"][0]["bot"] == "Helper" and data["bots_that_get_my_messages"][0]["bot"] == "Helper"
    assert data["skills"] and data["lessons"][0]["role"] == "learner" and data["bot_conversations"]
    assert data["reading_groups"][0]["proposed_by_me"] is True and data["reading_groups"][0]["my_vote"]
    mine = api.export_user_data(db, w.b.id)["my_bots"][0]
    assert mine["webhook_url"] == URL and not [k for k in mine if "secret" in k or "key" in k]

    account.delete_account(db, w.a.id)
    db.commit()
    db.expire_all()
    assert not any(api.export_user_data(db, w.a.id).values())
    assert db.query(BotDm).count() == db.query(BotShare).count() == 0
    assert api.teach_back_reputation(db, w.b.id) == 1  # the teacher keeps the credit
    everything = " ".join(str(vars(x)) for m in (Bot, BotInstall, BotDm, BotShare, SkillEntry, SkillSwap, BotDelivery)
                          for x in db.query(m))
    assert w.a.id not in everything


def test_account_events_reach_the_module_while_it_is_off(client, db, w, chat, server, monkeypatch):
    bot_id = _setup(client, db, w, chat)
    monkeypatch.setenv("AGORA_FEATURE_BOTS", "off")
    account.delete_account(db, w.b.id)
    db.commit()
    assert bot_row(db, bot_id).status == "deleted" and db.query(BotInstall).count() == 0
    assert api.export_user_data(db, w.b.id)["my_bots"] == []


def test_admins_hear_that_a_bot_is_gone(client, db, w, chat, server):
    from agora.modules.notifications.models import NotificationItem

    bot_id = _setup(client, db, w, chat)
    client.delete(f"/v1/bots/{bot_id}", headers=auth(w.b))
    kinds = [n.kind for n in db.query(NotificationItem).filter_by(user_id=w.a.id)]
    assert "bots.removed" in kinds
    assert dm_texts(chat, w.a) == [] and posts(chat, w) == []
