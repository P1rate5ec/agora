"""The Chats screen under the one contact rule (moderation.api.may_reach / reachable_ids).

A direct chat with someone blocked either way, banned, deactivated, deleted or age-held is not listed: no name, avatar
link, preview or unread count. In a group channel the conversation stays, but a message by such a member shows neither
their name nor its text and does not count as unread. Every reason gives the same answer, so a member cannot tell
"they blocked me" from "they left". When the account is back in good standing, the chat is listed again."""
from __future__ import annotations

import pytest

from agora.core.groups import create_group
from agora.core.sideeffects import drain as drain_side_effects
from tests.conftest import auth

NAME = "Zephyrine Quillfeather"
SECRET = "the kelp cultures bleached again"


def _hold(db, user):
    from agora.modules.account import agehold

    user.adult_confirmed, user.age_checked = False, True
    db.flush()
    assert agehold.hold(db, user)


def _apply(db, state: str, viewer, target) -> None:
    from agora.modules.moderation import service as moderation

    if state in ("banned", "deactivated", "deleted"):
        target.status = state
    elif state == "held":
        _hold(db, target)
    elif state == "unchecked":
        target.adult_confirmed, target.age_checked = False, False
    elif state == "blocked_by_target":
        moderation.block(db, target.id, viewer.id)
    elif state == "blocked_by_viewer":
        moderation.block(db, viewer.id, target.id)
    db.commit()


STATES = ["blocked_by_target", "blocked_by_viewer", "banned", "deactivated", "deleted", "held", "unchecked"]


def _world(db, make_user, chat):
    ann, bo, zed = make_user("Ann"), make_user("Bo"), make_user(NAME)
    g = create_group(db, "Kelp lab", ann.id, [bo.id, zed.id])
    drain_side_effects(db)
    db.commit()
    chat.send_as_user(bo.zulip_user_id, g.zulip_channel_id, "an earlier note", topic="t")
    chat.send_as_user(zed.zulip_user_id, g.zulip_channel_id, SECRET, topic="t")
    dm = chat.open_dm([ann.zulip_user_id, zed.zulip_user_id], "hello Ann")
    chat.send_as_user(zed.zulip_user_id, dm, SECRET)
    return ann, bo, zed, g, dm


def _list(client, user) -> dict:
    r = client.get("/v1/chat/conversations", headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def _conv(body, cid):
    return next((c for c in body["conversations"] if c["conversation_id"] == cid), None)


def test_ordinary_peer_is_listed(client, db, make_user, chat):
    ann, _bo, zed, g, dm = _world(db, make_user, chat)
    body = _list(client, ann)
    assert _conv(body, dm)["title"] == NAME and _conv(body, dm)["user_ids"] == [zed.id]
    grp = _conv(body, g.zulip_channel_id)
    assert grp["last_message"]["sender_name"] == NAME and SECRET in grp["last_message"]["preview"]
    assert grp["unread"] == 2


@pytest.mark.parametrize("state", STATES)
def test_unreachable_peer_never_surfaces(client, db, make_user, chat, state):
    ann, _bo, zed, g, dm = _world(db, make_user, chat)
    _apply(db, state, ann, zed)
    body = _list(client, ann)
    assert _conv(body, dm) is None
    assert client.get("/v1/chat/conversation", params={"id": dm}, headers=auth(ann)).status_code == 404
    grp = _conv(body, g.zulip_channel_id)
    assert grp is not None, "the group conversation stays"
    last = grp["last_message"]
    assert last["sender_name"] == "" and last["preview"] is None and last["hidden"] == "hidden"
    assert grp["unread"] == 1, "only Bo's message counts as unread"
    assert NAME not in str(body) and "Zephyrine" not in str(body) and SECRET not in str(body) and zed.id not in str(body)
    assert client.get("/v1/chat/unread", headers=auth(ann)).json()["total"] == 1


def _shape(body: dict, zed_dm: str) -> dict:
    """What the member sees, without ids that differ between two separate worlds."""
    return {"n": len(body["conversations"]), "total": body["total_unread"],
            "rows": sorted((c["kind"], c["title"], c["unread"], (c["last_message"] or {}).get("hidden"),
                            (c["last_message"] or {}).get("sender_name"), (c["last_message"] or {}).get("preview"))
                           for c in body["conversations"])}


def test_blocked_me_and_gone_look_the_same(client, db, make_user, chat):
    seen = {}
    for state in ("blocked_by_target", "banned", "deactivated", "deleted", "held"):
        ann, _bo, zed, _g, dm = _world(db, make_user, chat)
        _apply(db, state, ann, zed)
        seen[state] = _shape(_list(client, ann), dm)
    first = next(iter(seen.values()))
    assert all(v == first for v in seen.values()), seen


def test_reactivated_peer_is_listed_again(client, db, make_user, chat):
    ann, _bo, zed, g, dm = _world(db, make_user, chat)
    _apply(db, "deactivated", ann, zed)
    assert _conv(_list(client, ann), dm) is None
    zed.status = "active"
    db.commit()
    body = _list(client, ann)
    assert _conv(body, dm)["title"] == NAME
    assert _conv(body, g.zulip_channel_id)["last_message"]["sender_name"] == NAME
