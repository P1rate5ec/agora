"""Features whose name alone says something about a member never show it outside the app: push servers, locked screens and
digest e-mails get the generic line, even with previews on. The app itself shows the real notification."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.core.notify import notify
from agora.modules.notifications import mail, providers, pushprivacy, service
from agora.modules.notifications.models import EmailOutbox, NotificationItem, PushOutbox

PRIVATE = ["outsideear.update", "securemsg.new_device", "anomaly.match", "handover.offer"]
OTHERS = ["agents.brief", "bots.status", "signedskills.endorsed", "ftlabs.review", "humanhand.signed", "overmyshoulder.ping"]


@pytest.fixture
def fake():
    f = providers.FakeProvider()
    providers.set_providers({"ios": f, "android": f, "web": f})
    yield f
    providers.set_providers(None)


@pytest.mark.parametrize("previews", [False, True])
def test_push_is_always_generic(db, make_user, fake, previews):
    u = make_user("Ann")
    service.register_device(db, u.id, "ios", "t")
    service.update_prefs(db, u.id, push_include_body=previews)
    for kind in PRIVATE:
        notify(db, u.id, kind, "Private title", "Private text")
    assert sorted(r.message["kind"] for r in db.query(PushOutbox)) == sorted(PRIVATE)  # kept for the checks before sending
    service.process_outbox(db)
    assert len(fake.sent) == len(PRIVATE)
    for _token, msg in fake.sent:
        assert (msg.title, msg.body, msg.data["kind"]) == (pushprivacy.GENERIC_PUSH_TITLE, "", "agora.update")
        assert db.get(NotificationItem, msg.data["item_id"]).title == "Private title"


def test_other_features_follow_the_preview_setting(db, make_user, fake):
    for on in (False, True):  # a member each: more than six pushes in a quarter of an hour are folded into one
        u = make_user("Ann")
        service.register_device(db, u.id, "ios", f"t{on}")
        fake.sent.clear()
        service.update_prefs(db, u.id, push_include_body=on)
        for kind in OTHERS:
            notify(db, u.id, kind, "Real title", "Real text")
        service.process_outbox(db)
        assert {m.data["kind"] for _t, m in fake.sent} == set(OTHERS)
        assert {(m.title, m.body) for _t, m in fake.sent} == {("Real title", "Real text") if on else (pushprivacy.GENERIC_PUSH_TITLE, "")}


def test_digest_names_neither_the_feature_nor_the_text(db, make_user):
    u = make_user("Ann")
    u.email = "ann@example.org"
    service.update_prefs(db, u.id, kinds={"*": {"email_digest": True}}, email_include_body=True)
    notify(db, u.id, "handover.offer", "Private title", "Private text")
    notify(db, u.id, "bots.status", "Your bot is live", "Real text")
    db.commit()
    mail.send_digests(db, utcnow() + timedelta(minutes=1))
    text = db.query(EmailOutbox).one().text
    assert "Private t" not in text and "andover" not in text and "Something new in a private part of Agora" in text and "Your bot is live" in text and "Real text" in text


@pytest.mark.parametrize("kind", [*PRIVATE, *OTHERS, "agents.spend_limit", "byoagent.group_access"])
def test_nothing_of_a_switched_off_feature_arrives_or_shows(db, make_user, monkeypatch, fake, kind):
    u = make_user("Ann")
    service.register_device(db, u.id, "ios", "t")
    notify(db, u.id, kind, "Title", "Text")  # while it was on
    monkeypatch.setenv(f"AGORA_FEATURE_{kind.split('.')[0].upper()}", "off")
    notify(db, u.id, kind, "Title", "Text")
    assert db.query(NotificationItem).count() == 1 and service.list_items(db, u.id) == [] and service.unread_count(db, u.id) == 0
    service.process_outbox(db)
    assert fake.sent == []
