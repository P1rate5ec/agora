"""Queued pushes and e-mails are checked again when they are sent.

A row queued while everything was fine is dropped (status "dropped", never sent, never retried) when, before it is
sent, its module was switched off, the recipient was banned, deactivated or deleted, or the person who caused it may no
longer be reached or a block now stands between them. Held and never-checked recipients keep the older "skipped" (also
never sent). Security notices about the recipient's own account are exempt."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core.ids import utcnow
from agora.core.notify import notify
from agora.modules.notifications import mail, providers, service
from agora.modules.notifications.models import EmailOutbox, PushOutbox

LATER = timedelta(seconds=5)


@pytest.fixture
def fake():
    f = providers.FakeProvider()
    providers.set_providers({"ios": f, "android": f, "web": providers.WebPushProvider()})
    yield f
    providers.set_providers(None)


def _hold(db, user):
    from agora.modules.account import agehold

    user.adult_confirmed, user.age_checked = False, True
    db.flush()
    assert agehold.hold(db, user)


def _apply(db, state, recipient, actor):
    from agora.modules.moderation import service as moderation

    who, what = state.split(":")
    target = recipient if who == "recipient" else actor
    if what in ("banned", "deactivated", "deleted"):
        target.status = what
    elif what == "held":
        _hold(db, target)
    elif what == "blocked":  # the recipient blocked the actor / the actor blocked the recipient
        a, b = (recipient, actor) if who == "recipient" else (actor, recipient)
        moderation.block(db, a.id, b.id)
    db.commit()


def _queue_push(db, recipient, actor, kind="connect_request"):
    service.register_device(db, recipient.id, "ios", "tok-" + recipient.id)
    notify(db, recipient.id, kind, "New connect request", f"{actor.display_name} would like to connect.",
           {"request_id": "r1", "from_user_id": actor.id})
    db.commit()
    row = db.scalars(select(PushOutbox).where(PushOutbox.user_id == recipient.id)).one()
    assert row.status == "pending" and row.message.get("actor_id") == actor.id
    return row


def test_an_ordinary_row_is_sent(db, make_user, fake):
    ann, bo = make_user("Ann"), make_user("Bo")
    row = _queue_push(db, ann, bo)
    service.process_outbox(db, now=utcnow() + LATER)
    db.refresh(row)
    assert row.status == "sent" and len(fake.sent) == 1
    assert "actor_id" not in str(fake.sent[0][1])  # the actor id never leaves Agora


DROPPED = ["recipient:banned", "recipient:deactivated", "recipient:deleted",
           "actor:banned", "actor:deactivated", "actor:deleted", "actor:held", "recipient:blocked", "actor:blocked"]


@pytest.mark.parametrize("state", DROPPED)
def test_push_queued_before_a_state_change_is_dropped(db, make_user, fake, state):
    ann, bo = make_user("Ann"), make_user("Bo")
    row = _queue_push(db, ann, bo)
    _apply(db, state, ann, bo)
    stats = service.process_outbox(db, now=utcnow() + LATER)
    db.refresh(row)
    assert row.status == "dropped" and fake.sent == [] and stats.get("dropped") == 1
    service.process_outbox(db, now=utcnow() + timedelta(hours=2))  # never retried
    db.refresh(row)
    assert row.status == "dropped" and fake.sent == []


def test_push_to_a_held_recipient_is_never_sent(db, make_user, fake):
    ann, bo = make_user("Ann"), make_user("Bo")
    row = _queue_push(db, ann, bo)
    _apply(db, "recipient:held", ann, bo)
    service.process_outbox(db, now=utcnow() + LATER)
    db.refresh(row)
    assert row.status in ("skipped", "dropped") and fake.sent == []


def test_push_of_a_module_switched_off_after_queueing_is_dropped(db, make_user, fake, monkeypatch):
    ann = make_user("Ann")
    service.register_device(db, ann.id, "ios", "tok")
    notify(db, ann.id, "paperrooms.summary_ready", "Summary ready", "", {"room_id": "x"})
    db.commit()
    monkeypatch.setenv("AGORA_FEATURE_PAPERROOMS", "off")
    service.process_outbox(db, now=utcnow() + LATER)
    row = db.scalars(select(PushOutbox)).one()
    assert row.status == "dropped" and fake.sent == []


def test_security_notice_to_the_account_itself_is_exempt(db, make_user, fake):
    ann = make_user("Ann")
    service.register_device(db, ann.id, "ios", "tok")
    ann.status = "deactivated"
    db.commit()
    service.deliver(db, ann.id, "security.new_sign_in", "New sign-in", "")
    db.commit()
    service.process_outbox(db, now=utcnow() + LATER)
    assert [r.status for r in db.scalars(select(PushOutbox))] == ["sent"] and len(fake.sent) == 1
    assert db.scalars(select(EmailOutbox)).one().status == "sent"


@pytest.mark.parametrize("state", ["banned", "deactivated", "deleted"])
def test_email_queued_before_the_recipient_became_unreachable_is_dropped(db, make_user, state):
    from agora.modules.notifications import emailer

    sender = emailer.FakeEmailSender()
    emailer.set_email_sender(sender)
    try:
        ann = make_user("Ann")
        row = mail.queue(db, ann.id, "digest", "Your Agora digest: 1 new", "text")
        db.commit()
        ann.status = state
        db.commit()
        mail.process_email_outbox(db, now=utcnow() + LATER)
        db.refresh(row)
        assert row.status == "dropped" and sender.sent == []
        mail.process_email_outbox(db, now=utcnow() + timedelta(hours=2))
        db.refresh(row)
        assert row.status == "dropped" and sender.sent == []
    finally:
        emailer.set_email_sender(None)


def test_email_of_a_module_switched_off_after_queueing_is_dropped(db, make_user, monkeypatch):
    from agora.modules.notifications import emailer

    sender = emailer.FakeEmailSender()
    emailer.set_email_sender(sender)
    try:
        ann = make_user("Ann")
        row = mail.queue(db, ann.id, "paperrooms.summary_ready", "Summary", "text")
        db.commit()
        monkeypatch.setenv("AGORA_FEATURE_PAPERROOMS", "off")
        mail.process_email_outbox(db, now=utcnow() + LATER)
        db.refresh(row)
        assert row.status == "dropped" and sender.sent == []
        monkeypatch.delenv("AGORA_FEATURE_PAPERROOMS")
        mail.process_email_outbox(db, now=utcnow() + timedelta(hours=2))
        assert sender.sent == []  # dropped stays dropped
    finally:
        emailer.set_email_sender(None)
