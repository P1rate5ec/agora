"""The bank contests the card payment of a survey: it waits, everybody concerned knows, and the bank's answer decides."""
import pytest

from agora.modules.payments.providers import get_provider
from agora.modules.surveys.models import Survey
from tests.conftest import auth
from tests.payments.helpers import event
from tests.surveys.test_card_payment import _kinds, _page, _pay, _run, _sound, _survey
from tests.surveys.test_surveys import _draft, _old


@pytest.fixture(autouse=True)
def _fresh_partner():
    get_provider("fake").refunds.clear()


@pytest.fixture
def live(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    _pay(client, db, c)
    assert _survey(client, owner, sid)["status"] == "live"
    return owner, sid, c


def _case(client, db, c, kind, eid, state, amount=500):
    assert event(client, c, kind, eid, amount, detail=f"dp_1:{state}").status_code == 200
    _run(db)


def _staff_list(client, make_user):
    r = client.get("/v1/surveys/moderation/queue", headers=auth(make_user("mod"), "moderator"))
    assert r.status_code == 200, r.text
    return r.json()


def test_a_live_survey_is_paused_and_goes_on_when_the_payment_stands(client, db, make_user, live):
    owner, sid, c = live
    _case(client, db, c, "dispute_open", "d1", "needs_response", None)
    _case(client, db, c, "dispute_debit", "d2", "needs_response")
    s = _survey(client, owner, sid)
    assert (s["status"], s["payment_hold"]) == ("paused", "open")
    assert _kinds(client, owner).count("surveys.payment_contested") == 1
    assert client.get(f"/v1/surveys/{sid}/take", headers=auth(_old(make_user, "reader"))).status_code in (404, 409)
    row = next(x for x in _staff_list(client, make_user) if x["id"] == sid)
    assert row["payment_hold"] == "open"
    r = client.post(f"/v1/surveys/{sid}/moderate", json={"action": "restore"}, headers=auth(make_user("m2"), "moderator"))
    assert r.status_code == 409 and "contested" in r.json()["detail"]
    _case(client, db, c, "dispute_credit", "d3", "won")
    _case(client, db, c, "dispute_closed", "d4", "won", None)
    s = _survey(client, owner, sid)
    assert (s["status"], s["payment_hold"]) == ("live", "") and _kinds(client, owner).count("surveys.payment_kept") == 1
    _sound(db)


def test_a_lost_case_ends_the_survey_and_pays_nothing_twice(client, db, live):
    owner, sid, c = live
    _case(client, db, c, "dispute_debit", "d2", "needs_response")
    _case(client, db, c, "dispute_closed", "d4", "lost", None)
    s = _survey(client, owner, sid)
    assert s["status"] == "closed" and s["payment_hold"] == "lost" and "surveys.payment_lost" in _kinds(client, owner)
    assert client.delete(f"/v1/surveys/{sid}", headers=auth(owner)).status_code in (200, 204)
    _run(db)
    assert get_provider("fake").refunds == []
    _sound(db)


def test_reports_keep_it_paused_after_the_bank_decided(client, db, live):
    owner, sid, c = live
    _case(client, db, c, "dispute_open", "d1", "needs_response", None)
    db.get(Survey, sid).reports = 99
    db.commit()
    _case(client, db, c, "dispute_closed", "d4", "won", None)
    s = _survey(client, owner, sid)
    assert (s["status"], s["payment_hold"]) == ("paused", "")


def test_an_ad_in_review_waits_too(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner, sponsored=True, sponsor_name="Lab Co")
    c = _page(client, db, owner, sid)
    _pay(client, db, c)
    _case(client, db, c, "dispute_open", "d1", "needs_response", None)
    s = _survey(client, owner, sid)
    assert (s["status"], s["payment_hold"]) == ("in_review", "open")
    mod = make_user("mod")
    r = client.post(f"/v1/surveys/{sid}/review", json={"decision": "approve"}, headers=auth(mod, "moderator"))
    assert r.status_code == 409, r.text
    _case(client, db, c, "dispute_closed", "d4", "won", None)
    assert client.post(f"/v1/surveys/{sid}/review", json={"decision": "approve"}, headers=auth(mod, "moderator")).status_code == 200


def test_contested_money_does_not_publish_a_draft(client, db, make_user, monkeypatch):
    """The case is opened before the paid draft was published: it is not published on contested money."""
    from agora.modules.surveys import billing

    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    with monkeypatch.context() as m:
        m.setattr(billing, "card_paid", lambda *a: None)
        _pay(client, db, c)
    _case(client, db, c, "dispute_open", "d1", "needs_response", None)
    from agora.modules.payments import orders

    orders.settle_orders(db)
    db.commit()
    _run(db)
    assert _survey(client, owner, sid)["status"] == "draft"
