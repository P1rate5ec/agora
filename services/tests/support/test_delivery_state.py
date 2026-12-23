"""Staff see when an e-mailed reply did not go out, and can send it again."""
from datetime import timedelta

import pytest

from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.core.sideeffects import SideEffect
from agora.modules.support import api, delivery, service
from agora.modules.support.mailer import FakeMailer, set_mailer
from agora.modules.support.models import Ticket
from tests.conftest import auth

MOD = "moderator"


@pytest.fixture
def fake():
    f = FakeMailer(fail_with=RuntimeError("relay down"))
    set_mailer(f)
    yield f
    set_mailer(None)


def _replied(client, db, staff, status="waiting"):
    client.post("/v1/support/contact", json={"email": "locked@example.org", "subject": "Can't sign in", "body": "My phone was lost."})
    db.expire_all()
    t = db.query(Ticket).one()
    r = client.post(f"/v1/support/queue/{t.id}/reply", headers=auth(staff, MOD), json={"body": "Reset sent.", "status": status})
    assert r.status_code == 200
    return t.id, r.json()


def _give_up(db):
    for h in range(1, 12):
        sideeffects.run_pending(db, now=utcnow() + timedelta(hours=h))
    db.commit()


def test_a_failed_reply_is_shown_in_the_queue_and_can_be_sent_again(client, db, make_user, fake):
    staff = make_user()
    tid, first = _replied(client, db, staff)
    assert first["email_delivery"] == "sending" and first["messages"][1]["email_delivery"] == "sending"  # sent after the commit
    assert client.get(f"/v1/support/queue/{tid}", headers=auth(staff, MOD)).json()["email_delivery"] == "retrying"
    assert first["messages"][0]["email_delivery"] is None  # the visitor's own message
    mid = first["messages"][1]["id"]
    url = f"/v1/support/queue/{tid}/messages/{mid}/resend"
    assert client.post(url, headers=auth(staff, MOD)).status_code == 409  # still being tried
    _give_up(db)
    seen = client.get(f"/v1/support/queue/{tid}", headers=auth(staff, MOD)).json()
    assert seen["email_delivery"] == "failed" and seen["messages"][1]["email_delivery"] == "failed"
    queue = client.get("/v1/support/queue", headers=auth(staff, MOD)).json()["items"]  # status is "waiting", yet it waits on staff
    assert [(i["id"], i["email_delivery"]) for i in queue] == [(tid, "failed")]
    assert api.open_work(db, None, utcnow())["replies_failed"] == 1
    assert client.post(url, headers=auth(make_user())).status_code == 403
    fake.fail_with = None
    r = client.post(url, headers=auth(staff, MOD))
    assert r.status_code == 200 and r.json()["email_delivery"] == "sending"
    db.expire_all()
    sideeffects.run_pending(db, now=utcnow() + timedelta(minutes=1))
    db.commit()
    assert fake.sent == [("locked@example.org", "Re: Can't sign in", "Reset sent.")] and fake.keys == [mid]
    assert client.get(f"/v1/support/queue/{tid}", headers=auth(staff, MOD)).json()["email_delivery"] == "sent"
    assert client.get("/v1/support/queue", headers=auth(staff, MOD)).json()["items"] == []
    assert client.post(url, headers=auth(staff, MOD)).status_code == 409


def test_closing_with_the_reply_does_not_hide_the_failure_but_closing_later_does(client, db, make_user, fake):
    staff = make_user()
    tid, _ = _replied(client, db, staff, status="closed")
    _give_up(db)
    assert delivery.failed_ticket_ids(db) == {tid}
    t = service.set_status(db, tid, "closed")
    t.closed_at = utcnow() + timedelta(minutes=5)
    db.flush()
    assert delivery.failed_ticket_ids(db) == set()


def test_a_reply_whose_finished_row_was_purged_reads_as_sent(client, db, make_user, fake):
    fake.fail_with = None
    staff = make_user()
    tid, _ = _replied(client, db, staff)
    db.query(SideEffect).delete()
    db.commit()
    assert client.get(f"/v1/support/queue/{tid}", headers=auth(staff, MOD)).json()["email_delivery"] == "sent"


def test_member_tickets_have_no_delivery_state_and_members_never_see_one(client, db, make_user):
    ann, staff = make_user(), make_user()
    t = client.post("/v1/support/tickets", headers=auth(ann), json={"category": "bug", "subject": "Broken", "body": "It is broken."}).json()
    client.post(f"/v1/support/queue/{t['id']}/reply", headers=auth(staff, MOD), json={"body": "Thanks."})
    assert client.get(f"/v1/support/queue/{t['id']}", headers=auth(staff, MOD)).json()["email_delivery"] is None
    mine = client.get(f"/v1/support/tickets/{t['id']}", headers=auth(ann)).json()
    assert "email_delivery" not in mine and all("email_delivery" not in m for m in mine["messages"])
