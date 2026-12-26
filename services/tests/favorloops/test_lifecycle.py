import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.core import events
from agora.modules.assists.models import Assist
from agora.modules.favorloops import api, service
from agora.modules.favorloops.models import FLLeg

from .conftest import NOTE


def statuses(db, user):
    return sorted(i["status"] for i in service.my_items(db, user.id))


def leg_of(db, lid, user, key="you_get"):
    return next(lg for lg in service.loop_view(db, lid, user.id)["legs"] if lg[key])


def test_an_accept_can_be_taken_back_while_others_have_not_answered(db, ring):
    (a, *_), lid = ring()
    service.respond(db, lid, a.id, True)
    assert service.respond(db, lid, a.id, False)["status"] == "declined"
    with pytest.raises(HTTPException):
        service.respond(db, lid, a.id, True)


def test_proposals_run_out_and_free_the_items(db, ring, later):
    (a, b, _c), lid = ring()
    service.respond(db, lid, a.id, True)
    assert api.find_loops(db, later(8)) == []  # b and c never answered: not put to them again
    assert service.loop_view(db, lid, a.id)["status"] == "expired"
    assert statuses(db, a) == statuses(db, b) == ["open", "open"]


def test_answering_after_the_date_expires_instead_of_joining(db, ring, monkeypatch, later):
    from agora.modules.favorloops import loops, views

    (a, *_), lid = ring()
    monkeypatch.setattr(views, "utcnow", lambda: later(8))
    monkeypatch.setattr(loops, "utcnow", lambda: later(8))
    assert service.respond(db, lid, a.id, True)["status"] == "expired"


def test_an_active_loop_nobody_finishes_closes_at_its_end_date(db, active, later):
    (a, b, c), lid = active()
    mine = leg_of(db, lid, a)
    service.confirm_leg(db, mine["id"], a.id, "done", NOTE)
    api.find_loops(db, later(61))
    view = service.loop_view(db, lid, b.id)
    assert view["status"] == "completed" and sorted(lg["status"] for lg in view["legs"]) == ["done", "failed", "failed"]
    assert "reserved" not in statuses(db, c)


def test_confirming_makes_one_assist_and_only_once(db, active):
    (a, *_), lid = active()
    mine = leg_of(db, lid, a)
    service.confirm_leg(db, mine["id"], a.id, "done", NOTE)
    with pytest.raises(HTTPException) as err:
        service.confirm_leg(db, mine["id"], a.id, "done", NOTE)
    assert err.value.status_code == 409
    with pytest.raises(HTTPException):
        service.retry_assist(db, mine["id"], a.id)
    assert len(db.scalars(select(Assist)).all()) == 1


def test_a_refused_thank_you_is_said_and_can_be_sent_later(db, active, monkeypatch):
    from agora.core.errors import Conflict
    from agora.modules.assists import api as assists

    (a, b, c), lid = active()
    real = assists.give

    def refuse(*args, **kwargs):
        raise Conflict("you already thanked this person recently")

    monkeypatch.setattr(assists, "give", refuse)
    mine = leg_of(db, lid, a)
    view = service.confirm_leg(db, mine["id"], a.id, "done", NOTE)
    got = next(lg for lg in view["legs"] if lg["you_get"])
    assert got["status"] == "done" and "already thanked" in got["assist_missing"]
    monkeypatch.setattr(assists, "give", real)
    giver = next(u for u in (b, c) if u.id == got["giver_id"])
    with pytest.raises(HTTPException):
        service.retry_assist(db, mine["id"], giver.id)
    again = service.retry_assist(db, mine["id"], a.id)
    assert next(lg for lg in again["legs"] if lg["you_get"])["assist_id"]


def test_note_is_checked_before_the_favour_is_recorded(db, active, monkeypatch):
    from agora.modules.moderation import api as mod

    (a, *_), lid = active()
    monkeypatch.setattr(mod, "check_text", lambda t: (False, ["spam"]))
    mine = leg_of(db, lid, a)
    with pytest.raises(HTTPException):
        service.confirm_leg(db, mine["id"], a.id, "done", NOTE)
    assert db.get(FLLeg, mine["id"]).status == "pending"


def test_stepping_out_leaves_the_other_favours_open(db, active):
    (a, b, c), lid = active()
    view = service.leave(db, lid, a.id)
    assert view["status"] == "active" and not view["can_leave"]
    assert sorted(lg["status"] for lg in view["legs"]) == ["failed", "failed", "pending"]
    assert statuses(db, a) == ["paused", "paused"]  # not proposed again while a is away
    with pytest.raises(HTTPException):
        service.leave(db, lid, a.id)
    rest = next(lg for lg in view["legs"] if lg["status"] == "pending")
    receiver = next(u for u in (b, c) if u.id == rest["receiver_id"])
    assert service.confirm_leg(db, rest["id"], receiver.id, "done", NOTE)["status"] == "completed"


def test_a_failed_favour_is_told_to_the_other_person_and_not_proposed_again(db, active):
    from agora.modules.notifications.models import NotificationItem as Notification

    (a, b, c), lid = active()
    for u in (a, b, c):
        mine = leg_of(db, lid, u, "you_give")
        service.confirm_leg(db, mine["id"], u.id, "failed", "no time")
    assert service.loop_view(db, lid, a.id)["status"] == "cancelled"
    kinds = {n.kind for n in db.scalars(select(Notification))}
    assert "favorloops.failed" in kinds
    assert api.find_loops(db) == []


@pytest.mark.parametrize("event", ["user.banned", "user.deactivated"])
def test_a_suspended_member_leaves_open_loops_and_is_not_matched(db, ring, event):
    from agora.core.models import User

    (a, b, _c), lid = ring()
    db.get(User, a.id).status = "banned"
    db.flush()
    events.publish(db, event, {"user_id": a.id})
    assert service.loop_view(db, lid, b.id)["status"] == "cancelled"
    assert api.find_loops(db) == [] and statuses(db, b) == ["open", "open"]


def test_deleting_an_account_mid_loop_keeps_the_others_parts(db, active):
    (a, b, _c), lid = active()
    api.delete_user_data(db, a.id)
    view = service.loop_view(db, lid, b.id)
    assert view["status"] == "active" and a.id not in str(view) and a.display_name not in str(view)
    assert "Someone who left" in str(view)
    assert sorted(lg["status"] for lg in view["legs"]) == ["failed", "failed", "pending"]
    assert api.export_user_data(db, a.id) == {"items": [], "loops": [], "notes": []}
    assert all(a.id not in (lg.giver_id, lg.receiver_id) for lg in db.scalars(select(FLLeg)))


def test_cancelling_an_old_loop_never_frees_an_item_already_in_a_new_one(db, active, make_user, add):
    (a, _b, c), lid = active()
    mine = leg_of(db, lid, a, "you_give")  # a gives b
    service.confirm_leg(db, mine["id"], a.id, "failed", "")
    d = make_user()
    add(a, "need", 3)  # a new need, so a's freed offer can go into a second loop
    add(d, "need", 0)
    add(d, "offer", 3)
    api.find_loops(db)
    a_offer = next(i for i in service.my_items(db, a.id) if i["kind"] == "offer")
    before = a_offer["status"]
    service.leave(db, lid, c.id)
    assert next(i for i in service.my_items(db, a.id) if i["id"] == a_offer["id"])["status"] == before == "reserved"
