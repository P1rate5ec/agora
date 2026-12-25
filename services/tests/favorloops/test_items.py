import pytest
from fastapi import HTTPException

from agora.modules.favorloops import api, service
from agora.modules.favorloops.guard import check_item
from tests.conftest import auth


@pytest.mark.parametrize("over", [{"hours": float("nan")}, {"hours": float("inf")}, {"hours": 0}, {"title": "  "},
                                  {"remote_ok": False, "region": " "}, {"constraints": {"x": "y" * 2000}}])
def test_bad_listings_are_refused(make_user, add, over):
    with pytest.raises(HTTPException):
        add(make_user(), "offer", **over)


@pytest.mark.parametrize("words", ["paid work at $50", "costs $ 20 an hour", "two weapons", "bacterial toxins",
                                   "handling pathogens", "payments accepted", "spare opioids"])
def test_guard_catches_plurals_and_prices(words):
    assert check_item(words, "", [], "skill")


def test_edit_reruns_the_screen_and_a_stopped_listing_stays_with_staff(db, make_user, add):
    u = make_user()
    i = add(u, "offer")
    assert service.update_item(db, i.id, u.id, {"title": "Spare human serum samples"}).status == "review"
    assert service.update_item(db, i.id, u.id, {"title": "statistics help"}).status == "review"
    mod = make_user()
    service.review(db, i.id, mod.id, True)
    assert service.update_item(db, i.id, u.id, {"hours": 4}).status == "open" and i.band == "M"


def test_a_moderator_cannot_clear_their_own_listing(db, make_user, add):
    u = make_user()
    i = add(u, "offer", title="Spare human serum samples")
    with pytest.raises(HTTPException) as err:
        service.review(db, i.id, u.id, True)
    assert err.value.status_code == 403


def test_pause_resume_remove(db, make_user, add, ring):
    u = make_user()
    i = add(u, "offer")
    assert service.pause(db, i.id, u.id).status == "paused"
    assert service.resume(db, i.id, u.id).status == "open"
    assert service.withdraw(db, i.id, u.id).status == "withdrawn"
    for act in (service.resume, service.pause):
        with pytest.raises(HTTPException):
            act(db, i.id, u.id)
    with pytest.raises(HTTPException):
        service.update_item(db, i.id, u.id, {"title": "back"})


def test_items_in_a_loop_cannot_be_changed(db, ring):
    (a, *_), _lid = ring()
    item = service.my_items(db, a.id)[0]
    for act in (service.pause, service.withdraw):
        with pytest.raises(HTTPException) as err:
            act(db, item["id"], a.id)
        assert err.value.status_code == 409
    with pytest.raises(HTTPException):
        service.update_item(db, item["id"], a.id, {"title": "x"})


def test_old_listings_lapse_until_listed_again(db, make_user, add, later):
    a, b = make_user(), make_user()
    for u, o, n in ((a, 0, 1), (b, 1, 0)):
        add(u, "offer", o)
        add(u, "need", n)
    assert api.find_loops(db, later(91)) == []
    item = service.my_items(db, a.id)[0]
    from agora.modules.favorloops.models import FLItem

    db.get(FLItem, item["id"]).expires_at = later(-1)
    db.flush()
    assert service.my_items(db, a.id)[0]["lapsed"] or service.my_items(db, a.id)[1]["lapsed"]
    assert service.resume(db, item["id"], a.id).status == "open"
    assert len(api.find_loops(db)) == 1


def test_one_person_cannot_flood_the_list(db, make_user, add, monkeypatch):
    from agora.modules.favorloops import items

    monkeypatch.setattr(items, "MAX_LIVE_ITEMS", 2)
    u = make_user()
    add(u, "offer")
    add(u, "offer")
    with pytest.raises(HTTPException) as err:
        add(u, "offer")
    assert err.value.status_code == 409


def test_item_routes_and_paging(client, db, make_user):
    u, other = make_user(), make_user()
    for n in range(3):
        r = client.post("/v1/favorloops/items", json={"kind": "offer", "title": f"help {n}"}, headers=auth(u))
        assert r.status_code == 200
    rows = client.get("/v1/favorloops/items/mine?limit=2", headers=auth(u)).json()
    rest = client.get("/v1/favorloops/items/mine?limit=2&offset=2", headers=auth(u)).json()
    assert len(rows) == 2 and len(rest) == 1
    iid = rows[0]["id"]
    assert client.patch(f"/v1/favorloops/items/{iid}", json={"title": "new"}, headers=auth(u)).json()["title"] == "new"
    for method, path in (("patch", ""), ("post", "/pause"), ("post", "/resume"), ("delete", "")):
        kwargs = {"json": {}} if method == "patch" else {}
        r = getattr(client, method)(f"/v1/favorloops/items/{iid}{path}", headers=auth(other), **kwargs)
        assert r.status_code == 404, path
    assert client.get("/v1/favorloops/loops/mine?limit=0", headers=auth(u)).status_code == 422


def test_notes_between_members(client, db, active, ring):
    (a, b, _c), lid = active()
    url = f"/v1/favorloops/loops/{lid}/messages"
    r = client.post(url, json={"body": "Tuesday afternoon?"}, headers=auth(a))
    assert r.status_code == 200 and r.json()[0]["mine"]
    seen = client.get(url, headers=auth(b)).json()
    assert [(m["name"], m["body"]) for m in seen] == [(a.display_name, "Tuesday afternoon?")]
    assert client.post(url, json={"body": "   "}, headers=auth(a)).status_code == 400
    assert api.export_user_data(db, a.id)["notes"][0]["body"] == "Tuesday afternoon?"
    db.commit()
    api.delete_user_data(db, a.id)
    db.commit()
    assert client.get(url, headers=auth(b)).json() == []


def test_no_notes_before_the_loop_is_on(client, ring):
    (a, *_), lid = ring()
    url = f"/v1/favorloops/loops/{lid}/messages"
    assert client.get(url, headers=auth(a)).json() == []
    assert client.post(url, json={"body": "hello"}, headers=auth(a)).status_code == 409
