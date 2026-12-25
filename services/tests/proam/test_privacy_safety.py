import pytest

from agora.core import events, groups
from agora.modules.moderation import api as mod
from agora.modules.moderation import service as mod_service
from agora.modules.proam import api as pa_api
from agora.modules.proam.location import has_location, is_location_name, region_problem

from .helpers import DATA, assigned, body, get, new_request, offer, post, profile, send


@pytest.fixture
def world(make_user):
    return make_user("Sci"), make_user("Hob"), make_user("Hob2")


@pytest.mark.parametrize("text", [
    "45.4215, -75.6972", "at 45.42215 -75.69719 roof", "lat 45.4 long 75.7", "45.42N, 75.69W", "45°25′N 75°41′W",
    "geo:45.4,-75.6", "87M6C9QJ+VX", "///filled.count.soap", "12 Maple Grove Street", "123 main street",
    "K1A 0B1", "SW1A 1AA", "https://maps.google.com/?q=my+house", "https://www.openstreetmap.org/#map=18/45/-75",
    "https://maps.app.goo.gl/abc", "https://example.org/p?lat=45.4&lon=-75.6", "https://example.org/45.4215%2C%20-75.6972",
])
def test_precise_locations_are_recognised(text):
    assert has_location(text), text


@pytest.mark.parametrize("text", [
    "clear skies", "magnitude 9.5 then 9.75", "8 inch Dobsonian, 1200 mm focal length", "a 20 minute drive",
    "3 nights of data", "https://example.org/photo.jpg", "seeing 2.5 arcsec, airmass 1.21", "Seestar S50",
])
def test_ordinary_notes_are_not_locations(text):
    assert not has_location(text), text


def test_region_is_coarse_and_takes_any_language():
    for ok in ("CA-ON", "Ontario", "Québec", "São Paulo", "St. John's, Newfoundland", "Kraków"):
        assert region_problem(ok) is None, ok
    for bad in ("Elm Street", "45.4, -75.6", "Apt 4", "a, b, c, d", "filled.count.soap", "Ottawa K1A"):
        assert region_problem(bad), bad
    for name in ("gps", "site_lat", "Latitude (deg)", "homeAddress", "coordinates", "GPSPosition"):
        assert is_location_name(name), name
    for name in ("magnitude", "plate solve", "how long", "region", "flat frames"):
        assert not is_location_name(name), name


def test_location_cannot_leak_through_any_amateur_field(client, world):
    sci, hob, _ = world
    for extra in ({"bio": "I observe from 45.4215, -75.6972"}, {"skills": ["12 Main Street"]},
                  {"equipment": [{"kind": "telescope", "detail": "at 87M6C9QJ+VX"}]}):
        r = client.put("/v1/proam/profile", json=extra, headers={"Authorization": f"Bearer dev:{hob.id}"})
        assert r.status_code == 400, extra
    profile(client, hob)
    rid = new_request(client, sci)
    assert post(client, f"/requests/{rid}/claim", hob, {"note": "come to 12 Main Street"}).status_code == 400
    cid = offer(client, rid, hob)
    post(client, f"/claims/{cid}/decide", sci, {"accept": True})
    for bad in ({"notes": "I was at 45.4215, -75.6972"}, {"links": ["https://maps.google.com/?q=45.4,-75.6"]},
                {"metadata": {**DATA["metadata"], "where": "my garden"}},
                {"metadata": {**DATA["metadata"], "site_lat": 45.4}},
                {"metadata": {**DATA["metadata"], "region": "12 Main Street"}},
                {"links": ["https://user:pw@example.org/x"]}, {"links": ["http://example.org"]}):
        assert post(client, f"/claims/{cid}/submissions", hob, {**DATA, **bad}).status_code == 400, bad


def test_researcher_cannot_ask_for_exact_location(client, world):
    sci, _, _ = world
    for name in ("latitude", "GPS position", "home_address"):
        r = post(client, "/requests", sci, body(data_format={"fields": {name: {"type": "number"}}}))
        assert r.status_code == 400 and "region" in r.json()["detail"], name


@pytest.mark.parametrize("fields", [
    {"a": "number"}, {"a": {"type": "blob"}}, {"a": {"type": "enum"}}, {"a": {"type": "number", "min": 5, "max": 1}},
    {"a": {"type": "number", "min": "x"}}, {"": {"type": "string"}}, {f"f{i}": {"type": "string"} for i in range(31)},
])
def test_bad_data_formats_are_refused_not_crashing(client, world, fields):
    assert post(client, "/requests", world[0], body(data_format={"fields": fields})).status_code == 400


def test_field_order_is_kept_and_values_are_checked(client, world):
    sci, hob, _ = world
    fmt = {"fields": {"zeta": {"type": "integer"}, "alpha": {"type": "enum", "values": ["a", "b"]},
                      "ok": {"type": "boolean", "required": False}}}
    rid, cid = assigned(client, sci, hob, data_format=fmt)
    assert get(client, f"/requests/{rid}", hob).json()["data_format"]["order"] == ["zeta", "alpha", "ok"]
    for meta in ({"zeta": 1.5, "alpha": "a"}, {"zeta": 1, "alpha": "c"}, {"zeta": True, "alpha": "a"}, {"alpha": "a"}):
        assert post(client, f"/claims/{cid}/submissions", hob, {"metadata": meta}).status_code == 400, meta
    assert post(client, f"/claims/{cid}/submissions", hob, {"metadata": {"zeta": 3, "alpha": "b"}}).status_code == 201


@pytest.mark.parametrize("kw", [
    {"specs": "Use a drone to photograph the field from above."},
    {"specs": "Fly near the eagle nest and film the chicks."},
    {"specs": "Ask your neighbours to fill in a questionnaire."},
    {"specs": "Decrypt the police radio traffic you hear."},
    {"required_skills": ["handling wildlife"]},
    {"data_format": {"fields": {"blood pressure": {"type": "number"}}}},
    {"data_format": {"fields": {"seen": {"type": "enum", "values": ["roost", "nothing"]}}}},
])
def test_safety_check_reads_every_part_of_a_request(client, world, kw):
    r = post(client, "/requests", world[0], body(**kw))
    assert r.json()["status"] == "pending_review", r.json()


def test_held_request_reaches_nobody_and_reviewer_is_someone_else(client, world, make_user, db):
    sci, hob, _ = world
    profile(client, hob)
    rid = new_request(client, sci, declared_hazards=True)
    assert get(client, f"/requests/{rid}/matches", sci).json() == []
    assert post(client, f"/requests/{rid}/claim", hob).status_code in (404, 409)
    assert post(client, f"/review-queue/{rid}", sci, {"accept": True}).status_code == 403
    own = client.post(f"/v1/proam/review-queue/{rid}", json={"accept": True},
                      headers={"Authorization": f"Bearer dev:{sci.id}:moderator"})
    assert own.status_code == 403
    mod_user = make_user("Mod")
    staff = {"Authorization": f"Bearer dev:{mod_user.id}:moderator"}
    queued = client.get("/v1/proam/review-queue", headers=staff).json()
    assert queued[0]["requester_id"] == sci.id and queued[0]["review_reasons"] == ["hazards"]
    ok = client.post(f"/v1/proam/review-queue/{rid}", json={"accept": True, "note": "checked"}, headers=staff)
    assert ok.json()["status"] == "open"
    offer(client, rid, hob)
    # an approved request can still be taken down, which ends the offers on it
    down = client.post(f"/v1/proam/review-queue/{rid}", json={"accept": False, "note": "reported"}, headers=staff)
    assert down.json()["status"] == "blocked"
    assert get(client, "/claims/mine", hob).json()[0]["status"] == "declined"
    assert get(client, f"/requests/{rid}", hob).status_code == 404


def test_blocked_pairs_cannot_see_offer_send_or_message(client, world, db):
    sci, hob, hob2 = world
    profile(client, hob2)
    rid, cid = assigned(client, sci, hob)
    mod_service.block(db, sci.id, hob.id)
    db.commit()
    assert mod.is_blocked(db, sci.id, hob.id)
    assert get(client, f"/requests/{rid}", hob).status_code == 404
    assert get(client, "/requests", hob).json() == []
    assert get(client, f"/requests/{rid}/claims", sci).json() == []
    assert hob.id not in [m["user_id"] for m in get(client, f"/requests/{rid}/matches", sci).json()]
    mine = get(client, "/claims/mine", hob).json()[0]
    assert mine["available"] is False and "requester_name" not in mine and "title" in mine
    assert post(client, f"/claims/{cid}/submissions", hob, DATA).status_code == 409
    assert get(client, f"/profiles/{hob.id}", sci).status_code == 404
    assert post(client, f"/claims/{cid}/withdraw", hob).status_code == 200


def test_a_block_after_sending_does_not_take_away_owed_credit(client, world, db):
    sci, hob, _ = world
    _, cid = assigned(client, sci, hob)
    sid = send(client, cid, hob)
    mod_service.block(db, hob.id, sci.id)
    db.commit()
    r = post(client, f"/submissions/{sid}/decide", sci, {"accept": True, "note": "a message through the block"})
    assert r.status_code == 200
    assert get(client, "/claims/mine", hob).json()[0]["submission"]["review_note"] == ""
    assert get(client, "/profile", hob).json()["record"][0]["credit_type"] == "acknowledgement"


def test_paid_is_adults_only_and_test_money_only(client, world, make_user, db, monkeypatch):
    sci, hob, _ = world
    teen = make_user("Teen", adult_confirmed=False, age_checked=True)
    assert post(client, "/requests", sci, body(credit_type="paid", pay_amount_minor=500, currency="XYZ")).status_code == 400
    assert post(client, "/requests", sci, body(credit_type="paid", pay_amount_minor=10**9)).status_code == 400
    rid = new_request(client, sci, credit_type="paid", pay_amount_minor=500)
    free = new_request(client, sci, pay_amount_minor=999)
    assert get(client, f"/requests/{free}", sci).json()["pay_amount_minor"] is None
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # a younger member who passed the age check
    profile(client, teen)
    assert rid not in [r["id"] for r in get(client, "/requests", teen).json()]
    assert post(client, f"/requests/{rid}/claim", teen).status_code in (403, 404)
    assert post(client, "/requests", teen, body(credit_type="paid", pay_amount_minor=5)).status_code == 403
    monkeypatch.delenv("AGORA_MIN_AGE")
    profile(client, hob)
    cid = offer(client, rid, hob)
    deal = post(client, f"/claims/{cid}/decide", sci, {"accept": True}).json()["escrow_deal_id"]
    from agora.modules.escrow import api as escrow

    status = escrow.deal_status(db, deal)
    assert status["state"] == "draft" and not status["buyer_signed"] and not status["seller_signed"]


def test_missing_payment_draft_is_visible_and_can_be_retried(client, world, monkeypatch):
    sci, hob, _ = world
    from agora.modules.escrow import api as escrow

    real = escrow.create_deal

    def off(*a, **kw):
        raise RuntimeError("off")

    monkeypatch.setattr(escrow, "create_deal", off)
    _, cid = assigned(client, sci, hob, credit_type="paid", pay_amount_minor=500)
    assert get(client, "/claims/mine", hob).json()[0]["escrow_deal_id"] is None
    assert post(client, f"/claims/{cid}/payment-draft", sci).status_code == 409
    monkeypatch.setattr(escrow, "create_deal", real)
    assert post(client, f"/claims/{cid}/payment-draft", hob).status_code == 404
    assert post(client, f"/claims/{cid}/payment-draft", sci).json()["escrow_deal_id"]
    assert post(client, f"/claims/{cid}/payment-draft", sci).status_code == 409


def test_co_authorship_is_never_claimed_before_it_happened(client, world, db):
    sci, hob, _ = world
    g = groups.create_group(db, "Lab", sci.id)
    db.commit()
    rid, cid = assigned(client, sci, hob, credit_type="co_authorship", credit_group_id=g.id)
    assert "credit_group_id" not in get(client, f"/requests/{rid}", hob).json()
    sid = send(client, cid, hob)
    post(client, f"/submissions/{sid}/decide", sci, {"accept": True})
    credit = get(client, f"/requests/{rid}/submissions", sci).json()[0]["credit"]
    assert credit["recorded"] is False and "join" in credit["note"]
    assert post(client, f"/submissions/{sid}/credit", hob).status_code == 404
    assert post(client, f"/submissions/{sid}/credit", sci).json()["recorded"] is False
    groups.add_member(db, g.id, hob.id)
    db.commit()
    assert post(client, f"/submissions/{sid}/credit", sci).json()["recorded"] is True
    assert post(client, f"/submissions/{sid}/credit", sci).status_code == 409


def test_refused_assist_is_said_and_retryable(client, world, monkeypatch):
    sci, hob, _ = world
    from fastapi import HTTPException

    from agora.modules.assists import api as assists

    def refuse(*a, **kw):
        raise HTTPException(409, "you already thanked this person recently")

    monkeypatch.setattr(assists, "give", refuse)
    rid, cid = assigned(client, sci, hob, credit_type="assists")
    sid = send(client, cid, hob)
    post(client, f"/submissions/{sid}/decide", sci, {"accept": True})
    note = get(client, f"/requests/{rid}/submissions", sci).json()[0]["credit"]["note"]
    assert "already thanked" in note
    # Those words are addressed to the researcher; the helper reads something that makes sense to them.
    record = get(client, "/profile", hob).json()["record"][0]
    assert "already thanked" not in record["note"] and "not been sent yet" in record["note"]
    assert get(client, "/claims/mine", hob).json()[0]["credit_recorded"] is False
    monkeypatch.setattr(assists, "give", lambda *a, **kw: {})
    assert post(client, f"/submissions/{sid}/credit", sci).json()["recorded"] is True


def test_hidden_profile_and_export_delete(client, world, db):
    sci, hob, _ = world
    rid, cid = assigned(client, sci, hob)
    sid = send(client, cid, hob, notes="cold night", links=["https://example.org/a"])
    profile(client, hob, visible=False)
    assert get(client, f"/profiles/{hob.id}", sci).status_code == 404
    export = pa_api.export_user_data(db, hob.id)
    assert export["submissions"][0]["links"] == ["https://example.org/a"] and export["claims"][0]["id"] == cid
    assert pa_api.export_user_data(db, sci.id)["requests"][0]["id"] == rid
    events.publish(db, "user.deleted", {"user_id": hob.id})
    db.commit()
    left = get(client, f"/requests/{rid}/submissions", sci).json()[0]
    assert (left["id"], left["metadata"], left["links"], left["status"]) == (sid, {}, [], "withdrawn")


def test_deleting_the_researcher_leaves_no_one_stuck(client, world, db):
    sci, hob, _ = world
    _, cid = assigned(client, sci, hob)
    send(client, cid, hob)
    events.publish(db, "user.deleted", {"user_id": sci.id})
    db.commit()
    mine = get(client, "/claims/mine", hob).json()[0]
    assert mine["status"] == "expired" and mine["submission"]["status"] == "unreviewed"
    record = get(client, "/profile", hob).json()["record"]
    assert record[0]["credit_type"] == "unreviewed"
