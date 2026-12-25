"""The owner picks groups by name for one AI; admins are told and can remove it."""
from __future__ import annotations

from agora.core import groups as core_groups
from agora.modules.byoagent.models import AgentGroupGrant
from agora.modules.notifications.models import NotificationItem
from tests.byoagent.test_byoagent import grant, mk
from tests.conftest import auth


def _setup(client, make_user, db):
    owner, admin = make_user("Olive Owner"), make_user("Ada Admin")
    groups = {p: core_groups.create_group(db, f"Group {p}", admin.id, ai_policy=p) for p in ("post", "read", "humans_only")}
    for g in groups.values():
        core_groups.add_member(db, g.id, owner.id)
    db.commit()
    a, _ = mk(client, owner, ["groups.read"], name="Scout")
    return owner, admin, groups, a, f"/v1/byoagent/agents/{a['id']}/groups"


def _notes(db, user, kind):
    db.expire_all()
    return db.query(NotificationItem).filter_by(user_id=user.id, kind=kind).all()


def test_list_set_and_tell_admins(client, make_user, db):
    owner, admin, g, _a, url = _setup(client, make_user, db)
    rows = {r["group_id"]: r for r in client.get(url, headers=auth(owner)).json()["groups"]}
    assert rows[g["post"].id]["allowed"] == ["read", "draft", "post"] and rows[g["read"].id]["allowed"] == ["read", "draft"]
    assert rows[g["humans_only"].id]["allowed"] == [] and "people only" in rows[g["humans_only"].id]["note"]
    assert all(r["granted"] == [] and r["name"].startswith("Group ") for r in rows.values())
    body = {"groups": [{"group_id": g["post"].id, "scopes": ["read", "post"]}, {"group_id": g["read"].id, "scopes": ["read"]}]}
    r = client.put(url, json=body, headers=auth(owner))
    assert r.status_code == 200, r.text
    rows = {x["group_id"]: x for x in r.json()["groups"]}
    assert rows[g["post"].id]["granted"] == ["read", "post"] and rows[g["post"].id]["needs_permission"] == ["groups.post"]
    assert rows[g["read"].id]["needs_permission"] == []
    notes = _notes(db, admin, "byoagent.group_access")
    assert len(notes) == 2 and "Scout" in notes[0].body and "Olive Owner" in notes[0].body
    client.put(url, json=body, headers=auth(owner))  # nothing changed: nobody is told again
    assert len(_notes(db, admin, "byoagent.group_access")) == 2
    r = client.put(url, json={"groups": [body["groups"][1]]}, headers=auth(owner))
    assert {x["group_id"] for x in r.json()["groups"] if x["granted"]} == {g["read"].id}


def test_all_or_nothing(client, make_user, db):
    owner, _, g, _, url = _setup(client, make_user, db)
    for bad in ({"group_id": g["read"].id, "scopes": ["post"]}, {"group_id": g["humans_only"].id, "scopes": ["read"]},
                {"group_id": "nope", "scopes": ["read"]}, {"group_id": g["read"].id, "scopes": ["everything"]}):
        r = client.put(url, json={"groups": [{"group_id": g["post"].id, "scopes": ["read"]}, bad]}, headers=auth(owner))
        assert r.status_code == 400 and isinstance(r.json()["detail"], str)
    db.expire_all()
    assert db.query(AgentGroupGrant).count() == 0
    assert client.get(url, headers=auth(make_user())).status_code == 404
    assert client.put(url, json={"groups": []}, headers=auth(make_user())).status_code == 404


def test_admin_sees_names_and_removing_tells_the_owner(client, make_user, db):
    owner, admin, g, a, _ = _setup(client, make_user, db)
    gid = g["post"].id
    assert grant(client, owner, a["id"], gid, ["read"]).json()["group_name"] == "Group post"
    row = client.get(f"/v1/byoagent/groups/{gid}/agent-grants", headers=auth(admin)).json()[0]
    assert row["agent_name"] == "Scout" and row["owner_name"] == "Olive Owner" and row["is_ai"]
    assert client.delete(f"/v1/byoagent/groups/{gid}/agent-grants/{row['id']}", headers=auth(owner)).status_code == 403
    assert client.delete(f"/v1/byoagent/groups/{gid}/agent-grants/{row['id']}", headers=auth(admin)).status_code == 200
    note = _notes(db, owner, "byoagent.group_access_removed")
    assert len(note) == 1 and "Group post" in note[0].title and note[0].data == {"group_id": gid, "agent_id": a["id"]}
    client.delete(f"/v1/byoagent/groups/{gid}/agent-grants/{row['id']}", headers=auth(admin))
    assert len(_notes(db, owner, "byoagent.group_access_removed")) == 1
