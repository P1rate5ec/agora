"""Moderation notices and support replies to a paused or unchecked account are kept in-app (there after a release or
once the age check is done) but are not pushed or e-mailed while the account is paused. Other kinds stay dropped."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from agora.core.notify import notify
from agora.modules.notifications import providers, service
from agora.modules.notifications.models import EmailOutbox, NotificationItem, PushOutbox


@pytest.fixture
def fake():
    f = providers.FakeProvider()
    providers.set_providers({"ios": f, "android": f, "web": providers.WebPushProvider()})
    yield f
    providers.set_providers(None)


def _held(db, user):
    from agora.modules.account import agehold

    user.adult_confirmed, user.age_checked = False, True
    db.flush()
    assert agehold.hold(db, user)
    db.commit()


def _unchecked(db, user):
    user.adult_confirmed, user.age_checked = False, False
    db.commit()


@pytest.mark.parametrize("pause", [_held, _unchecked])
def test_moderation_and_support_notices_are_kept_but_not_sent(db, make_user, fake, pause):
    ann = make_user("Ann", age_checked=True)
    service.register_device(db, ann.id, "ios", "tok")
    service.update_prefs(db, ann.id, kinds={"*": {"email_digest": True}})
    db.commit()
    pause(db, ann)
    notify(db, ann.id, "moderation.warning", "A moderator sent you a warning", "Please keep it civil.")
    notify(db, ann.id, "support.reply", "Agora support replied", "Your ticket", {"ticket_id": "t1"})
    notify(db, ann.id, "questions.answered", "New answer", "")
    db.commit()
    kinds = sorted(db.scalars(select(NotificationItem.kind).where(NotificationItem.user_id == ann.id)))
    assert kinds == ["moderation.warning", "support.reply"]  # stored; the ordinary notice is still dropped
    assert db.scalars(select(PushOutbox)).all() == [] and db.scalars(select(EmailOutbox)).all() == []
    assert fake.sent == []


def test_kept_notices_are_listed_after_the_age_check(db, make_user, fake):
    ann = make_user("Ann", age_checked=True)
    _unchecked(db, ann)
    notify(db, ann.id, "moderation.removed", "Your content was removed", "")
    db.commit()
    ann.adult_confirmed, ann.age_checked = True, True
    db.commit()
    assert [i.kind for i in service.list_items(db, ann.id)] == ["moderation.removed"]
    assert service.unread_count(db, ann.id) == 1
