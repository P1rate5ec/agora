"""Small secure groups: members who accepted can write to each other there, and nowhere else."""
import pytest

from agora.core.models import EventLog
from tests.conftest import auth

from .helpers import URL, Phone, code


@pytest.fixture
def trio(client, make_user, connect):
    """Ada knows Ben and Cleo; Ben and Cleo do not know each other."""
    a, b, c = make_user("Ada"), make_user("Ben"), make_user("Cleo")
    connect(a, b)
    connect(a, c)
    return tuple(Phone(client, u).register() for u in (a, b, c))


def _group(a, *others) -> str:
    r = a.post("/groups", {"user_ids": [p.user.id for p in others]})
    assert r.status_code == 200, r.text
    return r.json()["conv"]


def _mine(p) -> list[dict]:
    return p.client.get(URL + "/groups", headers=auth(p.user)).json()["groups"]


def test_members_reply_to_each_other_after_accepting(trio):
    a, b, c = trio
    conv = _group(a, b, c)
    view = _mine(b)[0]
    assert view["my_state"] == "invited" and view["invited_by"]["display_name"] == "Ada"
    assert {m["display_name"]: m["state"] for m in view["members"]} == {"Ada": "joined", "Ben": "invited", "Cleo": "invited"}
    # nothing moves before people accept
    assert code(a.send([b], conv)) == "unknown_device" and code(b.send([a], conv)) == "unknown_device"
    assert a.keys_of(b.user, conv=conv)["users"] == {}
    b.post("/groups/accept", {"conv": conv})
    assert code(b.send([a, c], conv)) == "unknown_device"  # Cleo has not
    assert c.post("/groups/accept", {"conv": conv}).json()["version"] == 3
    keys = b.keys_of(c.user, conv=conv)
    assert keys["users"][c.user.id][0]["device_id"] == c.id and keys["info"][c.user.id]["display_name"] == "Cleo"
    assert b.send([a, c], conv).status_code == 200
    r = c.fetch().json()
    assert len(r["items"]) == 1 and r["people"] == {b.user.id: {"display_name": "Ben"}}
    # the group opens no other door between them
    assert b.keys_of(c.user)["users"] == {} and code(b.send([c])) == "unknown_device"


def test_more_than_one_person_needs_a_group(trio):
    a, b, c = trio
    assert code(a.send([b, c])) == "group_needed"


def test_only_contacts_can_be_invited_and_declining_is_final(trio, make_user, db):
    a, b, _ = trio
    stranger, bot = make_user(), make_user(is_agent=True, owner_user_id=a.user.id)
    for who in (stranger, bot):
        assert code(a.post("/groups", {"user_ids": [who.id]})) == "not_allowed"
    conv = _group(a, b)
    assert b.post("/groups/decline", {"conv": conv}).status_code == 200
    assert code(a.post("/groups/invite", {"conv": conv, "user_id": b.user.id})) == "not_allowed"
    sent = [e for e in db.query(EventLog).all() if e.type == "notify" and e.payload["kind"] == "securemsg.group_invite"]
    assert len(sent) == 1
    assert _mine(b)[0]["my_state"] == "declined"
    assert b.post("/groups/accept", {"conv": conv}).json()["my_state"] == "joined"  # they may change their mind


def test_owner_rules_leaving_and_handover(trio, client, make_user, connect):
    a, b, c = trio
    conv = _group(a, b, c)
    for p in (b, c):
        p.post("/groups/accept", {"conv": conv})
    assert b.post("/groups/remove", {"conv": conv, "user_id": c.user.id}).status_code == 403
    r = a.post("/groups/remove", {"conv": conv, "user_id": c.user.id}).json()
    assert [m["display_name"] for m in r["members"]] == ["Ada", "Ben"] and r["version"] == 4
    assert c.post("/groups/accept", {"conv": conv}).status_code == 404 and _mine(c) == []
    assert code(a.send([c], conv)) == "unknown_device" and code(c.send([a], conv)) == "unknown_device"
    a.post("/groups/leave", {"conv": conv})
    assert _mine(b)[0]["owner_user_id"] == b.user.id
    b.post("/groups/leave", {"conv": conv})
    assert _mine(b) == []


def test_strangers_learn_nothing_about_a_group(trio, client, make_user):
    a, b, _ = trio
    conv = _group(a, b)
    eve = Phone(client, make_user()).register()
    for path in ("accept", "decline", "leave"):
        assert eve.post(f"/groups/{path}", {"conv": conv}).status_code == 404
        assert eve.post(f"/groups/{path}", {"conv": "no-such-conversation"}).status_code == 404
    assert eve.keys_of(a.user, conv=conv) == {"users": {}, "info": {}}


def test_a_block_wins_inside_a_group(trio, client, db):
    a, b, c = trio
    conv = _group(a, b, c)
    for p in (b, c):
        p.post("/groups/accept", {"conv": conv})
    assert b.send([a, c], conv).status_code == 200
    r = client.post(f"/v1/moderation/blocks/{b.user.id}", headers=auth(c.user))
    assert r.status_code < 300, r.text
    assert c.items() == [] and len(a.items()) == 1  # only what was between the two is gone
    assert code(b.send([a, c], conv)) == "unknown_device" and b.send([a], conv).status_code == 200
    assert {m["display_name"]: m["reachable"] for m in _mine(c)[0]["members"]} == {"Ada": True, "Ben": False, "Cleo": True}


def test_size_limit(trio, make_user, connect):
    a, *_ = trio
    people = [make_user() for _ in range(10)]
    for p in people:
        connect(a.user, p)
    assert code(a.post("/groups", {"user_ids": [p.id for p in people]})) == "group_full"
    assert a.post("/groups", {"user_ids": [p.id for p in people[:9]]}).status_code == 200


def test_contact_picker_lists_connections_and_group_members(trio, make_user, db):
    from agora.core import groups as core_groups

    a, *_ = trio
    colleague, reader = make_user("Dee"), make_user("Eli")
    core_groups.create_group(db, "Lab", a.user.id, [colleague.id])
    core_groups.create_group(db, "Open talk", a.user.id, [reader.id], kind="discuss")
    db.commit()
    r = a.post("/contacts/query", {}).json()
    assert [(p["display_name"], p["has_device"]) for p in r["people"]] == [("Ben", True), ("Cleo", True), ("Dee", False)]
    assert [p["display_name"] for p in a.post("/contacts/query", {"q": "cl"}).json()["people"]] == ["Cleo"]
