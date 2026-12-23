"""Rows of one dead kind, so staff can replay one: ids, age and error class only."""
from agora.core.sideeffects import SideEffect
from tests.conftest import auth

URL = "/v1/staffaudit/outbox/dead/items"


def test_items_hold_no_key_payload_or_free_text(client, db, make_user):
    admin, mod = make_user("A"), make_user("M")
    for key, err in (("group:g1:add:u-secret", "BridgeError"), ("k2", "mail to someone@example.org failed"),
                     ("k3", "no handler registered")):
        db.add(SideEffect(kind="chat.add_members", key=key, payload={"secret": "do-not-show"}, status="dead", attempts=10,
                          last_error=err))
    db.add(SideEffect(kind="chat.other", key="z", payload={}, status="dead", attempts=1))
    db.commit()
    r = client.get(URL, params={"kind": "chat.add_members"}, headers=auth(admin, "admin"))
    assert r.status_code == 200, r.text
    assert r.json()["replayable"] is True
    items = r.json()["items"]
    assert sorted(i["error"] for i in items) == ["BridgeError", "no handler registered", "other"]
    assert set(items[0]) == {"id", "created_at", "attempts", "error"}
    assert not any(x in r.text for x in ("do-not-show", "u-secret", "someone@"))
    assert client.get(URL, params={"kind": "chat.add_members"}, headers=auth(mod, "moderator")).status_code == 403
    rid = items[0]["id"]
    assert client.post(f"/v1/staffaudit/outbox/dead/{rid}/replay", headers=auth(admin, "admin")).status_code == 200
    left = client.get(URL, params={"kind": "chat.add_members"}, headers=auth(admin, "admin")).json()["items"]
    assert rid not in {i["id"] for i in left} and len(left) == 2
