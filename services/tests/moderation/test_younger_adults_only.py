"""Younger members (passed the age check as 13-17) while Agora is adults-only (the default AGORA_MIN_AGE, 18).

Such an account stays a younger member whatever the minimum age: every protection keyed on `is_minor` keeps applying,
both before the hold job reaches it and once it is paused. Other people cannot see, find or reach it; nothing from
other people or features is delivered to it; the account itself can still download and delete its data.
(The feature-by-feature walk is in test_reach_matrix.py, states `held` and `younger_not_yet_held`.)"""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core.auth import AGE_CHECK_DETAIL
from agora.core.ids import utcnow
from agora.core.notify import notify
from agora.modules.account import agehold
from agora.modules.moderation import api as mod
from agora.modules.moderation import safety
from agora.modules.notifications import mail
from agora.modules.notifications import service as notes
from agora.modules.notifications.models import EmailOutbox, NotificationItem, PushOutbox
from agora.modules.profile import api as profile_api
from agora.modules.profile import service as profile_service
from agora.modules.profile.schemas import ProfileIn
from tests.conftest import auth


def _kid(db, make_user, monkeypatch, paused: bool):
    """A 13-17 member with a full profile, made while the minimum was 13; then the minimum is back at the default."""
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    kid = make_user("Kid", age_checked=True, adult_confirmed=False)
    profile_service.apply(db, kid.id, ProfileIn(display_name="Kid", bio="b", fields=["Physics"], languages=["en"],
                                                timezone="UTC", career_stage="student"))
    db.commit()
    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    if paused:
        assert agehold.hold(db, kid)
        db.commit()
    return kid


@pytest.fixture(params=["not_yet_paused", "paused"])
def kid(request, db, make_user, monkeypatch):
    return _kid(db, make_user, monkeypatch, request.param == "paused")


def test_still_a_younger_member_and_the_teen_rule_holds(db, make_user, kid):
    adult = make_user("Adult", age_checked=True)
    assert mod.is_minor(db, kid.id)
    assert safety.teen_pair_allowed(db, adult.id, kid.id) is False
    assert mod.may_reach(db, adult.id, kid.id) is False and mod.may_reach(db, kid.id, adult.id) is False
    assert safety.contact_prefs(db, kid.id)["limited"] is True
    agent = make_user("Kid's agent", is_agent=True, owner_user_id=kid.id)
    assert mod.is_minor(db, agent.id)
    assert not mod.is_minor(db, adult.id)
    never = make_user("Never checked", age_checked=False, adult_confirmed=False)
    assert not mod.is_minor(db, never.id)


def test_profile_is_shown_to_no_one_else(client, db, make_user, kid):
    viewer = make_user("Viewer", age_checked=True)
    assert profile_api.visible_profile(db, kid.id, viewer.id) is None
    assert profile_api.visible_profile(db, kid.id, None) is None
    assert client.get(f"/v1/profile/{kid.id}", headers=auth(viewer)).status_code in (403, 404)
    row = profile_service.get_row(db, kid.id)
    assert profile_service.defaults_for(row) == profile_service.MINOR_DEFAULT_VISIBILITY
    own = profile_api.visible_profile(db, kid.id, kid.id)
    assert own is not None and own["display_name"] == "Kid"  # the account still sees its own data


def test_no_connect_request_and_no_notification(client, db, make_user, kid):
    adult = make_user("Adult", age_checked=True)
    r = client.post("/v1/requests", json={"to_user_id": kid.id, "note": "hi"}, headers=auth(adult))
    assert r.status_code == 403
    db.expire_all()
    assert db.scalars(select(NotificationItem).where(NotificationItem.user_id == kid.id)).first() is None


def test_nothing_from_others_is_stored_pushed_or_emailed(db, make_user, kid):
    notes.register_device(db, kid.id, "android", "tok-kid")
    notify(db, kid.id, "group_invite", "You were invited", "", {"invited_by": "x"})
    notes.deliver(db, kid.id, "chat.message", "New message")
    db.flush()
    assert db.scalars(select(NotificationItem).where(NotificationItem.user_id == kid.id)).first() is None
    assert db.scalars(select(PushOutbox).where(PushOutbox.user_id == kid.id)).first() is None
    # notices about the account's own security still reach it
    assert notes.deliver(db, kid.id, "security.deletion_scheduled", "Your Agora account will be deleted") is not None


def test_push_and_email_queued_before_the_pause_are_not_sent(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    kid = make_user("Kid", age_checked=True, adult_confirmed=False)
    notes.register_device(db, kid.id, "android", "tok-kid")
    notes.deliver(db, kid.id, "group_invite", "You were invited")
    row = mail.queue(db, kid.id, "digest", "Your Agora digest", "text")
    db.commit()
    assert db.scalars(select(PushOutbox).where(PushOutbox.user_id == kid.id)).first() is not None
    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    assert agehold.hold(db, kid)
    db.commit()
    stats = notes.process_outbox(db, now=utcnow() + timedelta(days=1))
    assert stats.get("skipped") == 1 and stats["sent"] == 0
    assert db.scalars(select(PushOutbox).where(PushOutbox.user_id == kid.id)).one().status == "skipped"
    assert mail.send_row(db, row, utcnow() + timedelta(seconds=1)) == "skipped"
    assert db.get(EmailOutbox, row.id).status == "skipped"


def test_the_account_can_still_export_and_delete(client, kid):
    r = client.post("/v1/account/export", headers=auth(kid))
    assert not (r.status_code == 403 and r.json().get("detail") == AGE_CHECK_DETAIL), r.text
    r = client.delete("/v1/account/me", headers=auth(kid))
    assert not (r.status_code == 403 and r.json().get("detail") == AGE_CHECK_DETAIL), r.text
