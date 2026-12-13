"""Third-pass audit P2-1, P2-11, P2-12: awards respect the contact rule, younger members' rank is not public by
default, and the export needs a recent sign-in."""
from __future__ import annotations

import time
from datetime import timedelta

from sqlalchemy import select

from agora.core.ids import utcnow
from agora.modules.moderation import api as mod
from agora.modules.moderation import safety
from agora.modules.notifications.models import NotificationItem
from agora.modules.reputation import service
from tests.conftest import auth

AWARDS = "/v1/reputation/awards"


def _award_notes(db, user_id: str) -> list:
    return list(db.scalars(select(NotificationItem).where(NotificationItem.user_id == user_id,
                                                         NotificationItem.kind == "reputation.award")))


def _adult_and_teen(db, make_user):
    adult = make_user("Stranger", age_checked=True, adult_confirmed=True)
    teen = make_user("Teen", age_checked=True, adult_confirmed=False)
    adult.created_at = utcnow() - timedelta(days=3)
    db.commit()
    return adult, teen


def test_stranger_adult_cannot_send_a_peer_award_to_a_teen(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # a younger member (13-17) is a member only while the minimum is 13
    adult, teen = _adult_and_teen(db, make_user)
    assert not mod.may_reach(db, adult.id, teen.id)
    r = client.post(AWARDS, json={"kind": "peer", "receiver_id": teen.id, "note": "DM me on another app, handle xyz"},
                    headers=auth(adult))
    assert r.status_code == 404  # same answer as a block or a missing member
    assert _award_notes(db, teen.id) == []
    me = client.get("/v1/reputation/me", headers=auth(teen)).json()
    assert me["awards"] == []


def test_connected_adult_can_award_a_teen(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # at 18 a 13-17 account is held and may be reached by no one
    adult, teen = _adult_and_teen(db, make_user)
    from agora.modules.requests import api as requests_api

    monkeypatch.setattr(requests_api, "are_connected", lambda d, a, b: True)
    r = client.post(AWARDS, json={"kind": "peer", "receiver_id": teen.id, "note": "Great answer"}, headers=auth(adult))
    assert r.status_code == 200, r.text
    assert len(_award_notes(db, teen.id)) == 1


def _silent(client, db, giver, rec) -> None:
    """The award answers 200 like any other, but the receiver is never told and never sees it (review M2)."""
    r = client.post(AWARDS, json={"kind": "peer", "receiver_id": rec.id, "note": "hello"}, headers=auth(giver))
    assert r.status_code == 200, r.text
    assert _award_notes(db, rec.id) == []
    me = client.get("/v1/reputation/me", headers=auth(rec)).json()
    assert me["awards"] == []


def test_muted_or_restricted_giver_is_silently_not_delivered(client, db, make_user):
    giver, rec, other = make_user(), make_user(), make_user()
    safety.mute(db, rec.id, giver.id)
    safety.restrict(db, rec.id, other.id)
    db.commit()
    for g in (giver, other):
        _silent(client, db, g, rec)


def test_contact_preferences_apply_to_awards(client, db, make_user):
    giver, rec = make_user(), make_user()
    safety.set_contact_prefs(db, rec.id, "nobody", "refuse")
    db.commit()
    _silent(client, db, giver, rec)
    safety.set_contact_prefs(db, rec.id, "nobody", "filter")  # filtered folder does not exist for awards: not delivered
    db.commit()
    _silent(client, db, giver, rec)
    safety.set_contact_prefs(db, rec.id, "everyone", "filter")
    db.commit()
    assert client.post(AWARDS, json={"kind": "peer", "receiver_id": rec.id}, headers=auth(giver)).status_code == 200
    assert len(_award_notes(db, rec.id)) == 1


def _scrub(d: dict) -> dict:
    return {k: v for k, v in d.items() if k not in ("id", "created_at", "receiver_id")}


def test_award_to_a_receiver_who_muted_the_giver_looks_exactly_like_a_delivered_one(client, db, make_user, monkeypatch):
    from agora.modules.requests import api as requests_api

    giver, muter, friend = make_user("Giver"), make_user("Muter"), make_user("Friend")
    monkeypatch.setattr(requests_api, "are_connected", lambda d, a, b: True)
    safety.mute(db, muter.id, giver.id)
    db.commit()
    before_me = client.get("/v1/reputation/me", headers=auth(giver)).json()
    ok = client.post(AWARDS, json={"kind": "peer", "receiver_id": friend.id}, headers=auth(giver))
    hidden = client.post(AWARDS, json={"kind": "peer", "receiver_id": muter.id}, headers=auth(giver))
    assert ok.status_code == hidden.status_code == 200
    assert _scrub(ok.json()) == _scrub(hidden.json())
    # the giver's own views move the same way for both (allowance, Radiants), and the muter's views are untouched
    after_me = client.get("/v1/reputation/me", headers=auth(giver)).json()
    assert after_me["peer_awards_left"] == before_me["peer_awards_left"] - 2
    assert client.get(f"/v1/reputation/user/{muter.id}", headers=auth(giver)).json() == \
        client.get(f"/v1/reputation/user/{muter.id}", headers=auth(friend)).json() | {}
    assert _award_notes(db, muter.id) == [] and len(_award_notes(db, friend.id)) == 1
    assert client.get("/v1/reputation/me", headers=auth(muter)).json()["awards"] == []
    assert service.export_user_data(db, muter.id)["awards_received"] == []
    assert len(service.export_user_data(db, giver.id)["awards_given"]) == 2
    # the weekly allowance still applies, so it cannot be used to spam
    client.post(AWARDS, json={"kind": "peer", "receiver_id": muter.id}, headers=auth(giver))
    assert client.post(AWARDS, json={"kind": "peer", "receiver_id": muter.id}, headers=auth(giver)).status_code == 429


def test_award_calls_the_single_may_reach_rule(client, db, make_user, monkeypatch):
    giver, rec = make_user(), make_user()
    seen: list[tuple[str, str]] = []
    real = mod.may_reach

    def spy(d, a, b):
        seen.append((a, b))
        return real(d, a, b)

    monkeypatch.setattr(mod, "may_reach", spy)
    assert client.post(AWARDS, json={"kind": "peer", "receiver_id": rec.id}, headers=auth(giver)).status_code == 200
    assert (giver.id, rec.id) in seen


# ---- P2-11 -----------------------------------------------------------------------------------------------------
def test_teen_rank_is_not_public_by_default(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # a younger member (13-17) is a member only while the minimum is 13
    adult, teen = _adult_and_teen(db, make_user)
    service.credit(db, teen.id, 20, "test", "x", from_user_id=make_user().id)
    db.commit()
    assert client.get("/v1/reputation/settings", headers=auth(teen)).json()["rank_visibility"] == "connections"
    out = client.get(f"/v1/reputation/user/{teen.id}", headers=auth(adult)).json()
    assert out == {"user_id": teen.id, "visible": False}
    flair = client.get(f"/v1/reputation/flair?ids={teen.id}", headers=auth(adult)).json()["items"]
    assert flair[teen.id] is None
    # Even a teen who picks "public" is not shown to adults the teen rule keeps apart.
    client.put("/v1/reputation/settings", json={"rank_visibility": "public"}, headers=auth(teen))
    assert client.get(f"/v1/reputation/user/{teen.id}", headers=auth(adult)).json()["visible"] is False
    peer = make_user("Peer", age_checked=True, adult_confirmed=False)
    assert client.get(f"/v1/reputation/user/{teen.id}", headers=auth(peer)).json()["visible"] is True
    assert client.get(f"/v1/reputation/user/{teen.id}", headers=auth(teen)).json()["visible"] is True


# ---- P2-12 -----------------------------------------------------------------------------------------------------
def test_reputation_export_needs_a_recent_sign_in(client, make_user):
    u = make_user()
    stale = {"Authorization": f"Bearer dev:{u.id}::at={int(time.time()) - 3600}"}
    r = client.get("/v1/reputation/me/export", headers=stale)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "reauth_required"
    assert client.get("/v1/reputation/me/export", headers=auth(u)).status_code == 200


def test_rank_is_hidden_when_the_teen_rule_cannot_be_checked(client, db, make_user, monkeypatch):
    """Review L7: the teen check fails closed when moderation is missing."""
    import sys

    from agora.modules.reputation import awards

    owner, viewer = make_user("Owner"), make_user("Viewer")
    service.settings_row(db, owner.id, create=True).rank_visibility = "public"
    db.commit()
    assert awards.public_view(db, owner.id, viewer.id)["visible"] is True  # control: moderation present
    import agora.modules.moderation as moderation_pkg

    monkeypatch.setitem(sys.modules, "agora.modules.moderation.api", None)  # import fails: module missing
    monkeypatch.delattr(moderation_pkg, "api")
    assert awards._teen_pair_ok(db, owner.id, viewer.id) is False
    assert awards.public_view(db, owner.id, viewer.id) == {"user_id": owner.id, "visible": False}


def test_no_award_reaches_a_13_17_account_while_the_minimum_is_18(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "18")
    adult, teen = _adult_and_teen(db, make_user)
    from agora.modules.requests import api as requests_api

    monkeypatch.setattr(requests_api, "are_connected", lambda d, a, b: True)
    r = client.post(AWARDS, json={"kind": "peer", "receiver_id": teen.id, "note": "Great answer"}, headers=auth(adult))
    assert r.status_code == 404 and _award_notes(db, teen.id) == []
