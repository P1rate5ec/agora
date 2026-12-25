"""Races, the two roles, blocks and bans, expiry, the on-camera notice and the production refusal."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import update

from agora.core import events
from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.modules.notifications.models import NotificationItem
from agora.modules.overmyshoulder import api, service
from agora.modules.overmyshoulder.models import Helper, HelpRequest, Ping, Rating
from tests.conftest import auth

URL = "/v1/overmyshoulder"


def _helper(db, user, on_call=True):
    service.upsert_helper(db, user.id, "", ["confocal"], ["en"], "UTC", [])
    if on_call:
        service.set_on_call(db, user.id, 60)


def _setup(db, make_user, n=2):
    r = make_user("Rita Requester")
    hs = [make_user(f"Hal Helper {i}") for i in range(n)]
    for h in hs:
        _helper(db, h)
    rid = api.request_help(db, r.id, "confocal", "no signal")["id"]
    return r, hs, db.get(HelpRequest, rid)


def _matched(db, make_user):
    r, (h, other), req = _setup(db, make_user)
    service.accept(db, req.id, h.id)
    for u in (r, h):
        service.acknowledge_camera(db, req.id, u.id)
    return r, h, other, req


def _kinds(db, user):
    db.flush()
    return [n.kind for n in db.query(NotificationItem).filter_by(user_id=user.id).all()]


def _refused(fn, *args, status=409):
    with pytest.raises(HTTPException) as e:
        fn(*args)
    assert e.value.status_code == status
    return str(e.value.detail)


def test_a_late_accept_loses_even_when_it_read_the_request_before_the_winner(db, make_user):
    _, (h1, h2), req = _setup(db, make_user)
    assert req.state == "dispatching"  # h2 has this copy in hand
    db.execute(update(HelpRequest).where(HelpRequest.id == req.id).values(state="matched", helper_id=h1.id, room_name="oms-a"),
               execution_options={"synchronize_session": False})
    _refused(service.accept, db, req.id, h2.id)
    db.refresh(req)
    assert (req.helper_id, req.room_name) == (h1.id, "oms-a")


def test_a_wave_is_sent_once(db, make_user):
    _, _, req = _setup(db, make_user, n=6)
    assert req.wave == 1
    db.execute(update(HelpRequest).where(HelpRequest.id == req.id).values(wave=2), execution_options={"synchronize_session": False})
    assert service.send_wave(db, req) == 0  # someone else already sent the next wave
    assert db.query(Ping).count() == 3


def test_earlier_waves_can_still_pick_up_and_give_up_withdraws_pings(db, make_user):
    r, hs, req = _setup(db, make_user, n=5)
    service.advance_due(db, utcnow() + timedelta(minutes=6))
    assert req.wave == 2 and db.query(Ping).filter_by(status="pinged").count() == 5
    for minutes in (12, 18, 24, 30):
        service.advance_due(db, utcnow() + timedelta(minutes=minutes))
    assert req.state == "unanswered" and db.query(Ping).filter_by(status="pinged").count() == 0
    assert all("overmyshoulder.ping" not in _kinds(db, h) for h in hs)
    assert "overmyshoulder.unanswered" in _kinds(db, r)


def test_block_ends_the_session_and_no_more_links_are_given(client, db, make_user):
    r, h, _, req = _matched(db, make_user)
    db.commit()
    assert client.get(f"{URL}/requests/{req.id}/session", headers=auth(r)).status_code == 200
    assert client.post(f"/v1/moderation/blocks/{r.id}", headers=auth(h)).status_code < 300
    db.refresh(req)
    assert req.state == "cancelled" and req.room_name is None
    for u in (r, h):
        assert client.get(f"{URL}/requests/{req.id}/session", headers=auth(u)).status_code == 409
    mine = client.get(f"{URL}/requests/mine", headers=auth(r)).json()[0]
    assert mine["helper_name"] is None


def test_link_is_refused_after_a_block_even_if_the_event_was_missed(db, make_user, monkeypatch):
    r, _, _, req = _matched(db, make_user)
    from agora.modules.moderation import api as mod

    monkeypatch.setattr(mod, "is_blocked", lambda db, a, b: True)
    _refused(service.session_for, db, req.id, r.id)


@pytest.mark.parametrize("event", ["user.banned", "user.deactivated"])
def test_banned_or_deactivated_accounts_end_what_is_open(db, make_user, event):
    r, h, _, req = _matched(db, make_user)
    events.publish(db, event, {"user_id": h.id})
    db.refresh(req)
    assert req.state == "cancelled" and "overmyshoulder.cancelled" in _kinds(db, r)
    assert db.query(Helper).filter_by(user_id=h.id).one().on_call_until is None


def test_deleting_the_helper_or_requester_clears_their_data(db, make_user):
    r, h, _, req = _matched(db, make_user)
    events.publish(db, "user.deleted", {"user_id": h.id})
    db.refresh(req)
    assert req.state == "cancelled" and db.query(Ping).filter_by(helper_id=h.id).count() == 0
    events.publish(db, "user.deleted", {"user_id": r.id})
    db.refresh(req)
    assert req.problem == "[deleted]" and req.room_name is None


def test_camera_notice_is_needed_before_joining(client, db, make_user):
    r, (h, _), req = _setup(db, make_user)
    db.commit()
    acc = client.post(f"{URL}/requests/{req.id}/accept", headers=auth(h)).json()
    assert acc["session"] is None and acc["state"] == "matched"
    resp = client.get(f"{URL}/requests/{req.id}/session", headers=auth(h))
    assert resp.status_code == 409 and "on-camera" in resp.json()["detail"]
    ack = client.post(f"{URL}/requests/{req.id}/camera-notice", headers=auth(h))
    assert ack.json()["my_camera_ack"] is True and ack.json()["requester_name"] == "Rita Requester"
    resp = client.get(f"{URL}/requests/{req.id}/session", headers=auth(h))
    assert resp.status_code == 200 and resp.headers["cache-control"] == "no-store"
    assert client.post(f"{URL}/requests/{req.id}/camera-notice", headers=auth(r)).status_code == 200


def test_pinged_helpers_never_learn_who_asked(client, db, make_user):
    _, (h, _), _ = _setup(db, make_user)
    db.commit()
    row = client.get(f"{URL}/pings", headers=auth(h)).json()[0]
    assert row["requester_id"] is None and row["requester_name"] is None and row["role"] == "pinged"


def test_production_without_signed_links_refuses_before_pinging_anyone(db, make_user, monkeypatch):
    r, _, _, req = _matched(db, make_user)
    monkeypatch.setattr(get_settings(), "env", "production")
    monkeypatch.delenv("AGORA_JITSI_APP_SECRET", raising=False)
    assert "not set up" in _refused(service.session_for, db, req.id, r.id)
    assert "not set up" in _refused(service.create_request, db, r.id, "confocal", "again")
    monkeypatch.setenv("AGORA_JITSI_APP_SECRET", "k" * 32)
    s = service.session_for(db, req.id, r.id)
    assert s["jwt"] and s["jwt_expires_minutes"] <= 30


def test_a_session_left_open_is_closed_by_the_worker(db, make_user):
    r, _, _, req = _matched(db, make_user)
    assert api.advance_due(db, utcnow() + timedelta(hours=3)) == 0
    assert api.advance_due(db, utcnow() + timedelta(hours=5)) == 1
    db.refresh(req)
    assert req.state == "completed" and req.room_name is None
    _refused(service.session_for, db, req.id, r.id)


def test_roles_for_every_action(client, db, make_user):
    r, h, _, req = _matched(db, make_user)
    eve = make_user("Eve")
    db.commit()
    base = f"{URL}/requests/{req.id}"
    for path in ("camera-notice", "complete", "cancel", "no-show", "leave"):
        assert client.post(f"{base}/{path}", headers=auth(eve)).status_code == 404, path
    for path in ("cancel", "no-show"):  # the requester's
        assert client.post(f"{base}/{path}", headers=auth(h)).status_code == 404, path
    assert client.post(f"{base}/leave", headers=auth(r)).status_code == 404  # the helper's
    assert client.post(f"{base}/rate", headers=auth(eve), json={"stars": 1}).status_code == 404
    assert client.post(f"{base}/report", headers=auth(eve), json={"reason": "spam"}).status_code == 404


def test_helper_can_step_back_and_others_are_asked(db, make_user):
    r, h, _, req = _matched(db, make_user)
    third = make_user("Third")
    _helper(db, third)
    service.leave(db, req.id, h.id)
    assert req.state == "dispatching" and req.helper_id is None and req.camera_ack == {}
    assert "overmyshoulder.left" in _kinds(db, r)
    assert service.ping_of(db, req, third.id).status == "pinged"
    assert db.query(Helper).filter_by(user_id=h.id).one().no_show_count == 0


def test_no_show_does_not_count_against_someone_who_opened_the_call(db, make_user):
    r, h, _, req = _matched(db, make_user)
    service.session_for(db, req.id, h.id)
    service.no_show(db, req.id, r.id)
    assert db.query(Helper).filter_by(user_id=h.id).one().no_show_count == 0


def test_one_rating_each_and_thanks_without_the_private_note(client, db, make_user, monkeypatch):
    r, h, _, req = _matched(db, make_user)
    service.complete(db, req.id, r.id)
    from agora.modules.assists import api as assists

    sent = {}
    monkeypatch.setattr(assists, "give", lambda db, g, rc, text, **kw: sent.update(text=text) or {"id": "a1"})
    res = service.rate(db, req.id, r.id, 4, "private words", give_assist=True)
    assert res == {"rated": True, "assist_id": "a1", "thanks": "sent"} and "private words" not in sent["text"]
    _refused(service.rate, db, req.id, r.id, 1)
    assert db.query(Rating).count() == 1 and db.query(Helper).filter_by(user_id=h.id).one().rating_sum == 4


def test_thanks_are_skipped_gracefully_when_assists_are_off(db, make_user, monkeypatch):
    r, _, _, req = _matched(db, make_user)
    service.complete(db, req.id, r.id)
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.assists import api as assists

    def off(*a, **k):
        raise FeatureUnavailable("assists")

    monkeypatch.setattr(assists, "give", off)
    assert service.rate(db, req.id, r.id, 5, give_assist=True)["thanks"] == "unavailable"
    assert db.query(Rating).count() == 1


def test_a_pinged_helper_can_report_without_learning_who_asked(client, db, make_user):
    r, (h, _), req = _setup(db, make_user)
    db.commit()
    resp = client.post(f"{URL}/requests/{req.id}/report", headers=auth(h), json={"reason": "spam", "details": "junk"})
    assert resp.status_code == 201 and resp.json() == {"reported": True}
    from agora.modules.moderation.models import Report

    rep = db.query(Report).one()
    assert rep.target_user_id == r.id and "no signal" in rep.details


def test_history_and_on_call(client, db, make_user):
    _, h, _, req = _matched(db, make_user)
    service.complete(db, req.id, h.id)
    db.commit()
    hist = client.get(f"{URL}/helped", headers=auth(h)).json()
    assert [x["id"] for x in hist] == [req.id] and hist[0]["requester_name"] == "Rita Requester" and not hist[0]["rated"]
    me = client.get(f"{URL}/helper", headers=auth(h)).json()
    assert me["on_call"] is True and me["on_call_until"].endswith("+00:00") and me["sessions"] == 1
    off = client.post(f"{URL}/helper/on-call", headers=auth(h), json={"minutes": 0}).json()
    assert off["on_call"] is False and off["on_call_until"] is None
    assert client.delete(f"{URL}/helper", headers=auth(h)).status_code == 204
    assert client.get(f"{URL}/helper", headers=auth(h)).status_code == 404


def test_paused_notifications_mean_not_asked(db, make_user, monkeypatch):
    from agora.modules.notifications import api as notifications

    monkeypatch.setattr(notifications, "listening", lambda db, ids, kind, now=None: set())
    r, h = make_user("R"), make_user("H")
    _helper(db, h)
    assert api.request_help(db, r.id, "confocal", "x")["state"] == "unanswered"


def test_second_opinion_once_and_plain_refusal_when_off(db, make_user, monkeypatch):
    r = make_user("R")
    rid = api.request_help(db, r.id, "HPLC", "Pressure spikes")["id"]
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.secondopinion import api as so

    def off(*a, **k):
        raise FeatureUnavailable("secondopinion")

    monkeypatch.setattr(so, "escalate", off)
    assert "not available" in _refused(service.to_secondopinion, db, rid, r.id)
    monkeypatch.setattr(so, "escalate", lambda *a, **k: {"id": "e1"})
    service.to_secondopinion(db, rid, r.id)
    _refused(service.to_secondopinion, db, rid, r.id)


def test_a_report_on_a_ping_does_not_show_the_reporter_whom_it_is_about(client, db, make_user):
    r, (h, _), req = _setup(db, make_user)
    db.commit()
    client.post(f"{URL}/requests/{req.id}/report", headers=auth(h), json={"reason": "spam", "details": "junk"})
    from agora.modules.moderation import api as mod

    seen = client.get("/v1/moderation/reports/mine", headers=auth(h)).text + str(mod.export_user_data(db, h.id))
    assert r.id not in seen


def test_helper_who_accepted_reports_under_their_own_name(client, db, make_user):
    _r, h, _, req = _matched(db, make_user)
    db.commit()
    client.post(f"{URL}/requests/{req.id}/report", headers=auth(h), json={"reason": "spam"})
    assert len(client.get("/v1/moderation/reports/mine", headers=auth(h)).json()) == 1


@pytest.mark.parametrize("how", ["no_show", "leave"])
def test_helpers_who_were_only_too_late_are_asked_again(db, make_user, how):
    r, h, other, req = _matched(db, make_user)
    assert db.query(Ping).filter_by(helper_id=other.id).one().status == "closed"
    if how == "no_show":
        service.no_show(db, req.id, r.id)
    else:
        service.leave(db, req.id, h.id)
    assert req.state == "dispatching"
    assert db.query(Ping).filter_by(helper_id=other.id).one().status == "pinged"
    assert _kinds(db, other).count("overmyshoulder.ping") == 1
    assert db.query(Ping).filter_by(helper_id=h.id).one().status in ("no_show", "declined")
    service.decline(db, req.id, other.id)
    assert req.state == "unanswered"  # nobody is asked twice after saying no


def test_no_id_of_a_deleted_member_stays(db, make_user):
    asker, h, _, req = _matched(db, make_user)
    helper = h.id
    service.complete(db, req.id, asker.id)
    api.delete_user_data(db, asker.id)
    api.delete_user_data(db, helper)
    db.commit()
    for model in (HelpRequest, Ping, Rating, Helper):
        for row in db.query(model):
            text = str({c.name: getattr(row, c.name) for c in model.__table__.columns})
            assert asker.id not in text and helper not in text


def test_finished_requests_go_after_the_retention_time(db, make_user):
    asker, _, _, req = _matched(db, make_user)
    later = utcnow() + timedelta(days=api.KEEP_DAYS + 1)
    assert api.purge_expired(db, later) == 0  # still open
    service.complete(db, req.id, asker.id)
    db.commit()
    assert api.purge_expired(db) == 0 and api.purge_expired(db, later) == 1
    assert not db.query(HelpRequest).count() and not db.query(Ping).count()
