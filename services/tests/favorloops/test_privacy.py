from agora.modules.favorloops import api, service
from agora.modules.moderation import service as moderation
from tests.conftest import auth

from .conftest import NOTE


def test_before_everyone_accepts_strangers_stay_anonymous(db, ring):
    (a, b, c), lid = ring()
    service.respond(db, lid, b.id, True)
    view = service.loop_view(db, lid, a.id)
    text = str(view)
    for other in (b, c):
        assert other.id not in text and other.display_name not in text
    assert view["accepted"] == {a.id: None} and view["accepted_count"] == 1
    third = next(lg for lg in view["legs"] if not lg["you_give"] and not lg["you_get"])
    assert third["gives"] == third["gets_for_receiver"] == "" and third["offer"] is None
    assert third["category"] and third["giver_name"].startswith("Person ")
    mine = next(lg for lg in view["legs"] if lg["you_give"])
    assert mine["gives"] and mine["need"]["title"]  # you can judge what you are asked to do


def test_names_appear_once_the_loop_is_on_and_the_order_follows_the_help(db, active):
    (a, b, c), lid = active()
    legs = service.loop_view(db, lid, a.id)["legs"]
    assert legs[0]["you_give"] and legs[-1]["you_get"]
    assert all(legs[i]["receiver_id"] == legs[(i + 1) % 3]["giver_id"] for i in range(3))
    assert {lg["giver_name"] for lg in legs} == {"You", b.display_name, c.display_name}
    assert all(lg["gives"] for lg in legs)


def test_a_loop_that_never_started_shows_nobody_elses_words(db, ring):
    (a, b, _c), lid = ring()
    service.respond(db, lid, b.id, False)
    view = service.loop_view(db, lid, a.id)
    assert view["status"] == "declined" and b.id not in str(view) and view["accepted"] == {a.id: None}
    for lg in view["legs"]:
        assert not lg["gets_for_receiver"] or lg["you_get"]
        assert not lg["gives"] or lg["you_give"]


def test_a_block_between_any_two_cancels_a_four_person_loop(db, active):
    (a, _b, c, _d), lid = active(4)
    moderation.block(db, a.id, c.id)  # they do not help each other directly
    view = service.loop_view(db, lid, a.id)
    assert view["status"] == "cancelled" and c.id not in str(view) and c.display_name not in str(view)
    assert service.loop_view(db, lid, c.id)["status"] == "cancelled"


def test_block_before_answers_cancels_and_frees_items(db, ring):
    (a, b, c), lid = ring()
    moderation.block(db, b.id, c.id)
    assert service.loop_view(db, lid, a.id)["status"] == "cancelled"
    assert {i["status"] for u in (a, b, c) for i in service.my_items(db, u.id)} == {"open"}
    assert api.find_loops(db) == []


def test_a_block_missed_by_the_event_is_caught_when_someone_answers(db, ring):
    from agora.modules.moderation.models import Block

    (a, b, c), lid = ring()
    db.add(Block(blocker_id=b.id, blocked_id=c.id))
    db.flush()
    assert service.respond(db, lid, a.id, True)["status"] == "cancelled"


def test_blocked_pair_never_in_a_four_loop(db, make_user, add):
    people = [make_user() for _ in range(4)]
    for i, u in enumerate(people):
        add(u, "offer", i)
        add(u, "need", (i - 1) % 4)
    moderation.block(db, people[1].id, people[3].id)
    db.commit()
    assert api.find_loops(db) == []


def test_every_route_hides_the_loop_from_outsiders(client, db, active, make_user):
    _people, lid = active()
    outsider = make_user()
    agent = make_user(is_agent=True, owner_user_id=outsider.id)
    leg = service.loop_view(db, lid, _people[0].id)["legs"][0]["id"]
    db.commit()
    for who in (outsider, agent):
        h = auth(who)
        assert client.get(f"/v1/favorloops/loops/{lid}", headers=h).status_code == 404
        assert client.get(f"/v1/favorloops/loops/{lid}/messages", headers=h).status_code == 404
        assert client.get("/v1/favorloops/loops/mine", headers=h).json() == []
    h = auth(outsider)
    assert client.post(f"/v1/favorloops/loops/{lid}/respond", json={"accept": True}, headers=h).status_code == 404
    assert client.post(f"/v1/favorloops/loops/{lid}/leave", headers=h).status_code == 404
    assert client.post(f"/v1/favorloops/loops/{lid}/messages", json={"body": "hi"}, headers=h).status_code == 404
    assert client.post(f"/v1/favorloops/legs/{leg}/confirm", json={"status": "done", "note": NOTE}, headers=h).status_code == 404
    assert client.post(f"/v1/favorloops/legs/{leg}/assist", headers=h).status_code == 404
    for path in (f"/loops/{lid}/respond", f"/loops/{lid}/leave", f"/legs/{leg}/assist"):
        assert client.post(f"/v1/favorloops{path}", json={"accept": True}, headers=auth(agent)).status_code == 403


def test_no_score_is_shown(db, ring):
    (a, *_), lid = ring()
    assert "score" not in str(service.loop_view(db, lid, a.id)).lower()
