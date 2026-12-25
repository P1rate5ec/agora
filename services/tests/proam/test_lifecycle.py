from datetime import timedelta

import pytest

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.proam import lifecycle
from agora.modules.proam.models import PAClaim, PACredit, PARequest, PASubmission

from .helpers import DATA, assigned, body, get, new_request, offer, post, profile, send


@pytest.fixture
def world(make_user):
    return make_user("Sci"), make_user("Hob"), make_user("Hob2")


@pytest.fixture
def notices():
    seen: list[tuple[str, str]] = []

    def listen(db, payload):
        seen.append((payload["user_id"], payload["kind"]))

    events._handlers["notify"].append(listen)
    yield seen
    events._handlers["notify"].remove(listen)


def _age(db, model, ident, **delta):
    row = db.get(model, ident)
    db.refresh(row)
    row.created_at = utcnow() - timedelta(**delta)
    db.commit()


def _deadline(db, rid, **delta):
    row = db.get(PARequest, rid)
    db.refresh(row)
    row.deadline = utcnow() + timedelta(**delta)
    db.commit()


def test_places_are_counted_until_the_work_is_done(client, world):
    sci, hob, hob2 = world
    rid, cid = assigned(client, sci, hob, max_takers=1)
    sid = send(client, cid, hob)
    post(client, f"/submissions/{sid}/decide", sci, {"accept": True})
    profile(client, hob2)
    assert post(client, f"/requests/{rid}/claim", hob2).status_code == 409
    assert get(client, f"/requests/{rid}", hob2).json()["spots_left"] == 0


def test_withdrawing_takes_the_sent_data_with_it(client, world, notices):
    sci, hob, _ = world
    rid, cid = assigned(client, sci, hob)
    sid = send(client, cid, hob)
    assert post(client, f"/claims/{cid}/withdraw", hob).status_code == 200
    assert (sci.id, "proam.withdrawn") in notices
    assert post(client, f"/submissions/{sid}/decide", sci, {"accept": True}).status_code == 409
    assert get(client, f"/requests/{rid}/submissions", sci).json()[0]["metadata"] == {}
    assert get(client, "/profile", hob).json()["record"] == []


def test_take_back_data_but_not_accepted_work(client, world):
    sci, hob, _ = world
    _, cid = assigned(client, sci, hob)
    sid = send(client, cid, hob)
    assert post(client, f"/submissions/{sid}/withdraw", sci).status_code == 404
    assert post(client, f"/submissions/{sid}/withdraw", hob).status_code == 200
    again = send(client, cid, hob)
    post(client, f"/submissions/{again}/decide", sci, {"accept": True})
    assert post(client, f"/submissions/{again}/withdraw", hob).status_code == 409


def test_turning_down_needs_a_reason_and_leaves_time_to_fix(client, world, db):
    sci, hob, _ = world
    rid, cid = assigned(client, sci, hob)
    sid = send(client, cid, hob)
    assert post(client, f"/submissions/{sid}/decide", sci, {"accept": False}).status_code == 400
    _deadline(db, rid, hours=-1)
    post(client, f"/submissions/{sid}/decide", sci, {"accept": False, "note": "blurry"})
    lifecycle.tick(db)
    db.commit()
    mine = get(client, "/claims/mine", hob).json()[0]
    assert mine["status"] == "assigned" and mine["can_submit"] and mine["resubmit_until"]
    send(client, cid, hob)


def test_only_one_of_two_answers_counts(client, world, db):
    sci, hob, _ = world
    _, cid = assigned(client, sci, hob)
    assert post(client, f"/claims/{cid}/decide", sci, {"accept": False}).status_code == 409
    sid = send(client, cid, hob)
    assert post(client, f"/claims/{cid}/submissions", hob, DATA).status_code == 409
    assert post(client, f"/submissions/{sid}/decide", sci, {"accept": True}).status_code == 200
    assert post(client, f"/submissions/{sid}/decide", sci, {"accept": True}).status_code == 409
    assert db.query(PACredit).count() == 1
    assert get(client, "/profile", hob).json()["accepted_count"] == 1


@pytest.mark.parametrize("row", [
    lambda s, c: PAClaim(request_id=c.request_id, user_id=c.user_id, status="pending"),
    lambda s, c: PASubmission(claim_id=s.claim_id, request_id=s.request_id, user_id=s.user_id),
])
def test_database_refuses_a_second_live_row(client, world, db, row):
    from sqlalchemy.exc import IntegrityError

    sci, hob, _ = world
    _, cid = assigned(client, sci, hob)
    sid = send(client, cid, hob)
    db.add(row(db.get(PASubmission, sid), db.get(PAClaim, cid)))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_close_edit_and_move_deadline(client, world, notices):
    sci, hob, hob2 = world
    profile(client, hob)
    rid = new_request(client, sci)
    edited = client.put(f"/v1/proam/requests/{rid}", json=body(title="New title"),
                        headers={"Authorization": f"Bearer dev:{sci.id}"})
    assert edited.json()["title"] == "New title" and edited.json()["status"] == "open"
    cid = offer(client, rid, hob)
    again = client.put(f"/v1/proam/requests/{rid}", json=body(), headers={"Authorization": f"Bearer dev:{sci.id}"})
    assert again.status_code == 409
    later = {"deadline": (utcnow() + timedelta(days=30)).isoformat()}
    assert post(client, f"/requests/{rid}/deadline", hob, later).status_code == 404
    assert post(client, f"/requests/{rid}/deadline", sci, later).status_code == 200
    assert post(client, f"/requests/{rid}/deadline", sci, {"deadline": "2001-01-01T00:00:00Z"}).status_code == 400
    assert post(client, f"/requests/{rid}/close", hob).status_code == 404
    assert post(client, f"/requests/{rid}/close", sci).status_code == 200
    assert post(client, f"/requests/{rid}/close", sci).status_code == 409
    assert (hob.id, "proam.ended") in notices
    assert get(client, "/claims/mine", hob).json()[0]["status"] == "declined"
    profile(client, hob2)
    assert post(client, f"/requests/{rid}/claim", hob2).status_code in (404, 409)
    assert post(client, f"/claims/{cid}/decide", sci, {"accept": True}).status_code == 409


def test_editing_a_stopped_request_goes_back_to_review(client, world, make_user):
    sci, _, _ = world
    mod = make_user("Mod")
    rid = new_request(client, sci, declared_hazards=True)
    client.post(f"/v1/proam/review-queue/{rid}", json={"accept": False, "note": "no"},
                headers={"Authorization": f"Bearer dev:{mod.id}:moderator"})
    r = client.put(f"/v1/proam/requests/{rid}", json=body(), headers={"Authorization": f"Bearer dev:{sci.id}"})
    assert r.json()["status"] == "pending_review"


def test_release_a_quiet_helper(client, world, notices):
    sci, hob, _ = world
    _, cid = assigned(client, sci, hob)
    assert post(client, f"/claims/{cid}/release", hob).status_code == 404
    send(client, cid, hob)
    assert post(client, f"/claims/{cid}/release", sci).status_code == 409
    _, other = assigned(client, sci, hob)
    assert post(client, f"/claims/{other}/release", sci).json()["status"] == "released"
    assert (hob.id, "proam.released") in notices


def test_deadline_expires_the_request_and_open_offers(client, world, db, notices):
    sci, hob, hob2 = world
    rid, cid = assigned(client, sci, hob)
    profile(client, hob2)
    other = offer(client, rid, hob2)
    _deadline(db, rid, hours=-1)
    assert rid not in [r["id"] for r in get(client, "/requests", hob2).json()]
    assert get(client, f"/requests/{rid}", sci).json()["status"] == "expired"
    assert post(client, f"/claims/{other}/decide", sci, {"accept": True}).status_code == 409
    assert lifecycle.tick(db)["expired"] == 1
    db.commit()
    assert lifecycle.tick(db) == {"expired": 0, "lapsed": 0, "reminded": 0, "unreviewed": 0}
    assert get(client, "/claims/mine", hob).json()[0]["status"] == "expired"
    assert (sci.id, "proam.expired") in notices and (hob2.id, "proam.ended") in notices
    later = {"deadline": (utcnow() + timedelta(days=3)).isoformat()}
    assert post(client, f"/requests/{rid}/deadline", sci, later).json()["status"] == "open"
    assert cid != other


def test_a_researcher_who_goes_quiet(client, world, db, notices):
    sci, hob, _ = world
    _, cid = assigned(client, sci, hob)
    sid = send(client, cid, hob)
    _age(db, PASubmission, sid, days=8)
    assert lifecycle.tick(db)["reminded"] == 1
    assert lifecycle.tick(db)["reminded"] == 0
    db.commit()
    _age(db, PASubmission, sid, days=15)
    lifecycle.tick(db)
    db.commit()
    assert (hob.id, "proam.waiting") in notices
    _age(db, PASubmission, sid, days=31)
    assert lifecycle.tick(db)["unreviewed"] == 1
    db.commit()
    assert get(client, "/profile", hob).json()["record"][0]["credit_type"] == "unreviewed"
    assert get(client, f"/profiles/{hob.id}", sci).json()["record"] == []
    # accepting late still gives the promised credit, once
    assert post(client, f"/submissions/{sid}/decide", sci, {"accept": True}).status_code == 200
    assert [c["credit_type"] for c in get(client, "/profile", hob).json()["record"]] == ["acknowledgement"]


def test_an_offer_nobody_answers_lapses(client, world, db):
    sci, hob, _ = world
    profile(client, hob)
    rid = new_request(client, sci, deadline=None)
    cid = offer(client, rid, hob)
    _age(db, PAClaim, cid, days=31)
    assert lifecycle.tick(db)["lapsed"] == 1


def test_lists_page_and_filter(client, world):
    sci, hob, _ = world
    profile(client, hob)
    a = new_request(client, sci, region="CA", title="Meteor counts", required_equipment=["camera"])
    b = new_request(client, sci, region="US-CA")
    c = new_request(client, sci)
    ids = lambda q: {r["id"] for r in get(client, f"/requests{q}", hob).json()}
    assert ids("?region=CA-ON") == {a, c}
    assert ids("?equipment=camera") == {a}
    assert ids("?q=meteor") == {a}
    assert ids("?kind=build") == set()
    assert len(ids("?limit=2")) == 2 and ids("?limit=2&offset=2") | ids("?limit=2") == {a, b, c}
    assert len(get(client, "/requests/mine?limit=1", sci).json()) == 1
    assert get(client, "/requests?limit=0", hob).status_code == 422


def test_daily_limit_on_requests(client, world):
    sci = world[0]
    for _ in range(20):
        new_request(client, sci)
    assert post(client, "/requests", sci, body()).status_code == 429



def test_each_notification_opens_the_tab_where_that_person_acts(client, world):
    sci, hob, _ = world
    links: list[tuple[str, str]] = []
    bodies: list[str] = []

    def listen(db, payload):
        links.append((payload["user_id"], payload["data"].get("link", "")))
        bodies.append(payload["body"])

    events._handlers["notify"].append(listen)
    try:
        _, cid = assigned(client, sci, hob)
        sid = send(client, cid, hob)
        post(client, f"/submissions/{sid}/decide", sci, {"accept": False, "note": "Try a clear night."})
    finally:
        events._handlers["notify"].remove(listen)
    assert set(links) == {(sci.id, "/pro-am?tab=requests"), (hob.id, "/pro-am?tab=work")}
    # The reason alone would not say which request it is about.
    assert bodies[-1].endswith(": Try a clear night.") and bodies[-1] != "Try a clear night."
