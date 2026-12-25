"""Limits, when things become visible, staff who are part of a conversation, and answers that arrive together."""
from datetime import UTC, datetime, timedelta

import pytest

from agora.core import events
from agora.modules.moderation.models import RateEvent
from agora.modules.outsideear import conversations, service, timing
from agora.modules.outsideear.models import Bar, Conversation, EarReport, EarRequest
from tests.conftest import auth
from tests.outsideear.helpers import SITUATION, _ask, _match

V = "/v1/outsideear"


def _back(db, model, **delta):
    for row in db.query(model).all():
        row.created_at = row.created_at - timedelta(**delta)
    db.commit()


def test_three_questions_a_week_means_a_week(client, world, db):
    body = {"situation": SITUATION, "topics": "authorship"}
    for _ in range(3):
        assert client.post(f"{V}/requests", json=body, headers=auth(world["req"])).status_code == 201
    for model in (RateEvent, EarRequest):
        _back(db, model, days=2)
    other = world["boss"]  # somebody else asking tidies up old rate events
    assert client.post(f"{V}/requests", json=body, headers=auth(other)).status_code == 201
    r = client.post(f"{V}/requests", json=body, headers=auth(world["req"]))
    assert r.status_code == 409 and "three questions" in r.json()["detail"]
    for model in (RateEvent, EarRequest):
        _back(db, model, days=6)
    assert client.post(f"{V}/requests", json=body, headers=auth(world["req"])).status_code == 201


def test_a_closed_conversation_shows_the_adviser_the_same_topics_whatever_ended_it(client, world, db):
    rows = []
    for how in ("close", "delete"):
        cid, clean = _match(client, world)
        if how == "close":
            client.post(f"{V}/conversations/{cid}/close", headers=auth(world["req"]))
        else:
            events.publish(db, "user.deleted", {"user_id": world["req"].id})
            db.commit()
        view = client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()
        row = next(c for c in client.get(f"{V}/conversations", headers=auth(clean)).json() if c["id"] == cid)
        rows.append((view["topics"], row["topics"], row["status"]))
    assert rows[0] == rows[1]


def test_a_refresh_does_not_show_when_the_other_person_wrote(client, world, db, monkeypatch):
    """Notices are delayed; so is what a page reload shows, by the same kind of steps."""
    monkeypatch.setattr(timing, "SHOW_DELAY", (2, 20))
    cid, clean = _match(client, world)
    asker = world["req"]
    rid = db.query(EarRequest).one().id
    # The asker does not see the acceptance to the minute.
    assert client.get(f"{V}/requests/{rid}", headers=auth(asker)).json()["status"] == "matching"
    assert client.get(f"{V}/conversations", headers=auth(asker)).json() == []
    assert client.get(f"{V}/conversations/{cid}", headers=auth(asker)).status_code == 404
    _back(db, Conversation, minutes=40)
    view = client.get(f"{V}/requests/{rid}", headers=auth(asker)).json()
    assert view["status"] == "matched" and view["conversation_id"] == cid
    for body in ("One", "Two"):
        client.post(f"{V}/conversations/{cid}/messages", json={"body": body}, headers=auth(clean))
    mine = client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()["messages"]
    assert [(m["body"], m["on_its_way"]) for m in mine] == [("One", True), ("Two", True)]
    theirs = client.get(f"{V}/conversations/{cid}", headers=auth(asker)).json()
    assert theirs["messages"] == []
    assert client.get(f"{V}/conversations", headers=auth(asker)).json()[0]["unread"] is False
    _back(db, conversations.EarMessage, minutes=40)
    theirs = client.get(f"{V}/conversations/{cid}", headers=auth(asker)).json()["messages"]
    assert [(m["body"], m["on_its_way"]) for m in theirs] == [("One", False), ("Two", False)]


def test_a_message_that_arrives_after_the_last_look_is_unread(client, world, db, monkeypatch):
    monkeypatch.setattr(timing, "SHOW_DELAY", (2, 20))
    cid, clean = _match(client, world)
    _back(db, Conversation, minutes=40)
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "One"}, headers=auth(clean))
    client.get(f"{V}/conversations/{cid}", headers=auth(world["req"]))  # looked while it was on its way
    _back(db, conversations.EarMessage, minutes=40)
    msg = db.query(conversations.EarMessage).one()
    arrived = timing.shown_at(msg.created_at, msg.id)  # on a quarter hour: how long after sending depends on the clock
    assert arrived < datetime.now(UTC)
    for looked, unread in ((arrived - timedelta(seconds=1), True), (arrived + timedelta(seconds=1), False)):
        db.query(Conversation).one().requester_read_at = looked
        db.commit()
        assert client.get(f"{V}/conversations", headers=auth(world["req"])).json()[0]["unread"] is unread


def test_shown_at_is_stable_and_falls_on_a_quarter_hour():
    sent = datetime(2026, 1, 5, 10, 3, 7, tzinfo=UTC)
    at = {timing.shown_at(sent, f"m{i}") for i in range(40)}
    assert len(at) > 1 and timing.shown_at(sent, "m1") == timing.shown_at(sent, "m1")
    assert all(a.minute % 15 == 0 and a.second == 0 and timedelta(minutes=2) <= a - sent <= timedelta(minutes=35) for a in at)


@pytest.mark.parametrize("who", ["reporter", "reported"])
def test_staff_who_are_part_of_a_conversation_cannot_handle_its_report(client, world, db, who):
    """An adviser who is also an admin must not use the staff side to learn who asked."""
    cid, clean = _match(client, world)
    r = client.post(f"{V}/conversations/{cid}/report", json={"reason": "other", "note": "x", "close": True}, headers=auth(clean))
    assert r.status_code == 200
    conv = db.get(Conversation, cid)
    db.delete(conv)  # the rule outlives the conversation
    db.commit()
    rep = db.query(EarReport).one()
    staff = auth(clean if who == "reporter" else world["req"], "admin")
    why = {"reason": "looking into this report"}
    for path, body in (("open", why), ("identity", why), ("resolve", {"action": "remove"})):
        r = client.post(f"{V}/admin/reports/{rep.id}/{path}", json=body, headers=staff)
        assert r.status_code == 409 and "another staff member" in r.json()["detail"], path
        assert world["req"].id not in r.text
    assert db.query(Bar).count() == 0


def test_a_report_about_a_deleted_account_can_be_closed(client, world, db, make_user):
    cid, clean = _match(client, world)
    events.publish(db, "user.deleted", {"user_id": world["req"].id})
    db.commit()
    client.post(f"{V}/conversations/{cid}/report", json={"reason": "other"}, headers=auth(clean))
    rep = db.query(EarReport).one()
    r = client.post(f"{V}/admin/reports/{rep.id}/resolve", json={"action": "remove"}, headers=auth(make_user("Mod"), "moderator"))
    assert r.status_code == 200 and db.query(Bar).count() == 0


def test_withdrawing_while_someone_accepts_ends_the_conversation_too(client, world, db):
    view = _ask(client, world)
    clean = world["adv"]["clean"]
    off = client.get(f"{V}/offers", headers=auth(clean)).json()[0]
    r = client.post(f"{V}/offers/{off['offer_id']}/respond", json={"accept": True}, headers=auth(clean))
    service.close_request(db, world["req"].id, view["id"])
    db.commit()
    assert db.get(Conversation, r.json()["conversation_id"]).status == "closed"
