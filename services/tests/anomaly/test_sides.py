"""What each side sees after somebody left, and what a group reads of a shared entry."""
from tests.anomaly.helpers import answer, log, matches, pair
from tests.conftest import auth


def test_whoever_left_sees_an_ended_match_not_a_button_that_fails(client, db, make_user):
    a, b = make_user(), make_user()
    mid = pair(client, db, a, b)
    entry = matches(client, a)[0]["my_entry_id"]
    client.patch(f"/v1/anomaly/entries/{entry}", headers=auth(a), json={"system": "HEK293 clone B2"})
    m = matches(client, a)[0]
    assert m["status"] == "closed" and m["ends_on"] is None
    assert answer(client, a, mid).status_code == 410
    assert matches(client, b)[0]["status"] == "pending"


def test_someone_who_said_no_cannot_tell_that_the_other_side_left(client, db, make_user):
    a, b = make_user(), make_user()
    mid = pair(client, db, a, b)
    said_no = answer(client, a, mid, False).json()
    entry = matches(client, b)[0]["my_entry_id"]
    client.delete(f"/v1/anomaly/entries/{entry}", headers=auth(b))
    assert matches(client, a)[0] == said_no
    r = answer(client, a, mid)
    assert r.status_code == 200 and r.json()["status"] == "pending"
    # And both can leave.
    mine = matches(client, a)[0]["my_entry_id"]
    client.patch(f"/v1/anomaly/entries/{mine}", headers=auth(a), json={"seek_match": False})
    assert matches(client, a)[0]["status"] == "closed"


def test_private_notes_stay_private_in_a_group(client, db, make_user):
    from agora.core import groups as cg

    a, b = make_user(), make_user()
    g = cg.create_group(db, "Lab", a.id, [b.id])
    db.commit()
    e = log(client, a, group_id=g.id).json()
    assert e["free_text"] == "private note"
    seen = client.get(f"/v1/anomaly/entries/{e['id']}", headers=auth(b)).json()
    assert seen["observed"] and seen["free_text"] is None
    assert "private note" not in client.get("/v1/anomaly/entries", headers=auth(b)).text
