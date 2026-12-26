"""Notifications naming another member follow the one contact rule when they are READ, not only when they are made.

Once the member who caused or is named by an item may no longer be seen by the recipient (a block either way, banned,
deactivated, deleted, held), the item keeps only a generic title: no name, no text, no actor, no id to open. Every
reason gives the same answer. When the account is back in good standing the item reads as before."""
from __future__ import annotations

import pytest

from agora.core.notify import notify
from tests.conftest import auth

NAME = "Zephyrine Quillfeather"
STATES = ["blocked_by_target", "blocked_by_viewer", "banned", "deactivated", "deleted", "held", "unchecked"]


def _apply(db, state, viewer, target):
    from agora.modules.moderation import service as moderation

    if state in ("banned", "deactivated", "deleted"):
        target.status = state
    elif state == "held":
        from agora.modules.account import agehold

        target.adult_confirmed, target.age_checked = False, True
        db.flush()
        assert agehold.hold(db, target)
    elif state == "unchecked":
        target.adult_confirmed, target.age_checked = False, False
    elif state == "blocked_by_target":
        moderation.block(db, target.id, viewer.id)
    else:
        moderation.block(db, viewer.id, target.id)
    db.commit()


def _world(db, make_user):
    ann, zed = make_user("Ann"), make_user(NAME)
    notify(db, ann.id, "connect_request", "New connect request", f"{NAME} would like to connect.",
           {"request_id": "r1", "from_user_id": zed.id})
    notify(db, ann.id, "matching.collision", f"Collision of the Week: {NAME}", "You both study kelp.",
           {"user_id": zed.id, "week": "2026-W50"})
    notify(db, ann.id, "group_join_approved", "You joined Kelp lab", "", {"group_id": "g1"})
    db.commit()
    return ann, zed


def _items(client, user):
    r = client.get("/v1/notifications", headers=auth(user))
    assert r.status_code == 200
    return r


def test_names_show_while_the_member_may_be_seen(client, db, make_user):
    ann, zed = _world(db, make_user)
    items = {i["kind"]: i for i in _items(client, ann).json()["items"]}
    assert items["connect_request"]["actor"] == {"user_id": zed.id, "display_name": NAME}
    assert NAME in items["matching.collision"]["title"]


@pytest.mark.parametrize("state", STATES)
def test_items_about_an_unreachable_member_are_neutral(client, db, make_user, state):
    ann, zed = _world(db, make_user)
    _apply(db, state, ann, zed)
    r = _items(client, ann)
    assert "Zephyrine" not in r.text and zed.id not in r.text
    items = {i["kind"]: i for i in r.json()["items"]}
    assert len(items) == 3
    req = items["connect_request"]
    assert req["actor"] is None and req["body"] == "" and req["title"] == "New notification on Agora"
    assert req["data"] == {"request_id": "r1", "link": "/requests"}  # leads to the list, names nobody
    assert items["group_join_approved"]["title"] == "You joined Kelp lab"  # items about no one are unchanged
    one = client.post(f"/v1/notifications/{req['id']}/read", headers=auth(ann))
    assert one.status_code == 200 and "Zephyrine" not in one.text and zed.id not in one.text


def test_blocked_me_and_gone_read_the_same(client, db, make_user):
    seen = {}
    for state in ("blocked_by_target", "banned", "deactivated", "deleted", "held"):
        ann, zed = _world(db, make_user)
        _apply(db, state, ann, zed)
        seen[state] = sorted((i["kind"], i["title"], i["body"], str(i["actor"]), sorted(i["data"]))
                             for i in _items(client, ann).json()["items"])
    first = next(iter(seen.values()))
    assert all(v == first for v in seen.values()), seen


def test_names_come_back_with_the_account(client, db, make_user):
    ann, zed = _world(db, make_user)
    _apply(db, "deactivated", ann, zed)
    assert "Zephyrine" not in _items(client, ann).text
    zed.status = "active"
    db.commit()
    assert NAME in _items(client, ann).text
