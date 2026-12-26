"""Notifications stay quiet: a flood is a few pushes and one digest, a conversation is one line, a muted or blocked
person makes no noise, quiet hours hold everything but security."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from agora.core.ids import utcnow
from agora.modules.moderation import service as moderation
from agora.modules.notifications import api, digest, emailer, mail, providers, service
from agora.modules.notifications.models import EmailOutbox, NotificationItem, PushOutbox
from tests.conftest import auth

NOW = utcnow().replace(hour=12, minute=0)


@pytest.fixture
def outbox():
    f = emailer.FakeEmailSender()
    emailer.set_email_sender(f)
    yield f
    emailer.set_email_sender(None)


@pytest.fixture
def phone():
    f = providers.FakeProvider()
    providers.set_providers({"ios": f, "android": f, "web": f})
    yield f
    providers.set_providers(None)


def _run_everything(db, start, hours):
    """The worker's jobs over some hours: the outboxes every 10 minutes, the digest job every hour."""
    for minute in range(0, hours * 60, 10):
        t = start + timedelta(minutes=minute)
        if minute % 60 == 0:
            mail.send_digests(db, now=t)
        service.process_outbox(db, now=t)
        mail.process_email_outbox(db, now=t)


def test_500_events_are_one_digest_and_a_few_pushes(db, make_user, outbox, phone):
    ann = make_user("Ann")
    service.register_device(db, ann.id, "ios", "tok")
    service.update_prefs(db, ann.id, kinds={"*": {"email_digest": True, "email": True}})
    for n in range(500):
        service.deliver(db, ann.id, "groups.task", f"Task {n} is due", now=NOW + timedelta(seconds=n), data={"group_id": "g"})
    _run_everything(db, NOW + timedelta(minutes=9), 20)
    assert len(outbox.sent) == 1, [m.subject for m in outbox.sent]
    text = outbox.sent[0].text
    assert "500" in outbox.sent[0].subject and "...and 492 more" in text
    assert text.count("\n- ") <= digest.MAX_LINES
    assert len(phone.sent) <= 8, len(phone.sent)


def test_a_loop_of_security_notices_is_a_handful_of_mails(db, make_user, outbox):
    ann = make_user("Ann")
    for n in range(500):
        service.deliver(db, ann.id, "security.new_login", f"New sign-in {n}", now=NOW + timedelta(seconds=n))
    _run_everything(db, NOW + timedelta(minutes=9), 3)
    assert len(outbox.sent) == mail.SECURITY_PER_HOUR + 1
    assert "more security notices" in outbox.sent[-1].text
    assert db.scalar(select(func.count()).select_from(NotificationItem)) == 500  # nothing is lost in the app


def test_one_conversation_is_one_line(db, make_user, phone):
    ann, bo = make_user("Ann"), make_user("Bo")
    service.register_device(db, ann.id, "ios", "tok")
    for n in range(20):
        service.deliver(db, ann.id, "chat.message", "New message from Bo", data={"sender_id": bo.id, "conversation_id": "c1"},
                        ref=f"m{n}", place="c1|", now=NOW + timedelta(seconds=n))
    service.deliver(db, ann.id, "chat.message", "New message from Bo", data={"sender_id": bo.id, "conversation_id": "c1"},
                    ref="m7", place="c1|", now=NOW + timedelta(seconds=30))  # the same event again
    items = service.list_items(db, ann.id)
    assert len(items) == 1 and items[0].data["count"] == 20 and items[0].title.startswith("20 new messages")
    service.process_outbox(db, now=NOW + timedelta(minutes=1))
    assert len(phone.sent) == 1


def test_blocked_is_nothing_and_muted_is_silent(db, make_user, outbox, phone):
    ann, bo, cy = make_user("Ann"), make_user("Bo"), make_user("Cy")
    service.register_device(db, ann.id, "ios", "tok")
    service.update_prefs(db, ann.id, kinds={"*": {"email_digest": True, "email": True}})
    moderation.block(db, ann.id, bo.id)
    from agora.modules.moderation.models import Mute

    db.add(Mute(muter_id=ann.id, muted_id=cy.id))
    db.flush()
    for who in (bo, cy):
        service.deliver(db, ann.id, "connect_request", "Connect request", who.display_name, {"from_user_id": who.id}, now=NOW)
    assert [i.data["from_user_id"] for i in service.list_items(db, ann.id)] == [cy.id]
    _run_everything(db, NOW + timedelta(minutes=1), 30)
    assert phone.sent == [] and outbox.sent == []


def test_quiet_hours_hold_push_and_digest_but_not_security(db, make_user, outbox, phone):
    ann = make_user("Ann")
    service.register_device(db, ann.id, "ios", "tok")
    night = NOW.replace(hour=23, minute=0)
    service.update_prefs(db, ann.id, kinds={"*": {"email_digest": True}}, quiet_start="22:00", quiet_end="07:00")
    service.deliver(db, ann.id, "feed.follow", "New follower", now=night)
    service.process_outbox(db, now=night)
    assert mail.send_digests(db, now=night)["queued"] == 0 and phone.sent == [] and outbox.sent == []
    service.deliver(db, ann.id, "security.new_login", "New sign-in", now=night)
    service.process_outbox(db, now=night)
    assert len(phone.sent) == 1 and len(outbox.sent) == 1
    morning = night + timedelta(hours=8, minutes=5)
    assert mail.send_digests(db, now=morning)["queued"] == 1
    assert service.process_outbox(db, now=morning)["sent"] == 1


# ---- digest --------------------------------------------------------------------------------------------------------

def test_weekly_digest_links_and_groups(client, db, make_user, outbox):
    ann = make_user("Ann")
    r = client.put("/v1/notifications/preferences", headers=auth(ann),
                   json={"digest_every": "weekly", "kinds": {"*": {"email_digest": True}}})
    assert r.status_code == 200 and r.json()["digest_every"] == "weekly"
    assert client.put("/v1/notifications/preferences", headers=auth(ann), json={"digest_every": "hourly"}).status_code == 422
    db.expire_all()
    for days in range(6):
        service.deliver(db, ann.id, "feed.follow", "Someone follows you", now=NOW - timedelta(days=days, hours=1))
    service.deliver(db, ann.id, "feed.mention", "You were mentioned in a post", data={"status_id": "77"},
                    now=NOW - timedelta(hours=2))
    service.deliver(db, ann.id, "outsideear.reply", "Ada answered your worry", now=NOW - timedelta(hours=2))
    assert mail.send_digests(db, now=NOW)["queued"] == 1
    assert mail.send_digests(db, now=NOW + timedelta(days=6))["queued"] == 0
    mail.process_email_outbox(db, now=NOW)
    text = outbox.sent[0].text
    assert "Someone follows you (6)" in text and "/home/post/77" in text and "\nFeed\n----" in text
    assert "worry" not in text and "Ada" not in text  # a private kind says only that there is something
    assert mail.send_digests(db, now=NOW + timedelta(days=7))["empty"] == 1  # nothing new, no mail


def test_digest_leaves_out_read_items_and_people_who_are_gone(db, make_user, outbox):
    ann, bo = make_user("Ann"), make_user("Bo")
    service.update_prefs(db, ann.id, kinds={"*": {"email_digest": True}})
    seen = service.deliver(db, ann.id, "feed.follow", "New follower", now=NOW - timedelta(hours=2))
    service.mark_read(db, ann.id, seen.id)
    service.deliver(db, ann.id, "connect_request", "Bo wants to connect", data={"from_user_id": bo.id}, now=NOW - timedelta(hours=1))
    bo.status = "banned"
    db.flush()
    assert mail.send_digests(db, now=NOW) == {"queued": 0, "empty": 1, "skipped": 0}


def test_digest_never_carries_somebody_elses_link(db, make_user, outbox):
    ann = make_user("Ann")
    service.update_prefs(db, ann.id, kinds={"*": {"email_digest": True}}, email_include_body=True)
    service.deliver(db, ann.id, "feed.follow", "www.evil.example says hi", "see https://evil.example/x", now=NOW - timedelta(hours=1))
    mail.send_digests(db, now=NOW)
    mail.process_email_outbox(db, now=NOW)
    assert "evil" not in outbox.sent[0].text


# ---- addresses that must not be written to -------------------------------------------------------------------------

def _event(client, body, secret="s3cret"):
    return client.post("/v1/notifications/mail-events", json=body, headers={"X-Agora-Mail-Secret": secret})


def test_bounce_and_complaint_hook(client, db, make_user, outbox, monkeypatch):
    ann = make_user("Ann")
    monkeypatch.delenv("AGORA_MAIL_EVENTS_SECRET", raising=False)
    assert _event(client, {}).status_code == 503
    monkeypatch.setenv("AGORA_MAIL_EVENTS_SECRET", "s3cret")
    assert _event(client, {}, "wrong").status_code == 401
    assert _event(client, {"type": "bounce", "email": ann.email, "permanent": False}).json() == {"used": 0}
    assert _event(client, {"type": "delivered", "email": ann.email}).json() == {"used": 0}
    assert _event(client, [{"RecordType": "SpamComplaint", "Email": ann.email.upper()}, 7]).json() == {"used": 1}
    c = client.get("/v1/notifications/controls", headers=auth(ann)).json()
    assert c["email"]["problem"] == "complaint"
    service.update_prefs(db, ann.id, kinds={"*": {"email_digest": True}})
    service.deliver(db, ann.id, "feed.follow", "New follower", now=NOW - timedelta(hours=1))
    assert mail.send_digests(db, now=NOW)["queued"] == 0
    service.deliver(db, ann.id, "security.new_login", "New sign-in", now=NOW)
    assert len(outbox.sent) == 1  # a complaint stops everything but security
    db.commit()
    assert client.post("/v1/notifications/mail-retry", headers=auth(ann)).json() == {"problem": None}
    assert _event(client, {"events": [{"event": "hard_bounce", "recipient": ann.email}]}).json() == {"used": 1}
    service.deliver(db, ann.id, "security.new_login", "New sign-in", now=NOW)
    assert len(outbox.sent) == 1  # the mailbox is not there: nothing at all
    row = db.scalars(select(EmailOutbox).order_by(EmailOutbox.created_at.desc(), EmailOutbox.id)).first()
    assert ann.email not in str(row.last_error)
    db.commit()
    assert [client.post("/v1/notifications/mail-retry", headers=auth(ann)).status_code for _ in range(2)] == [200, 200]
    assert client.get("/v1/notifications/controls", headers=auth(ann)).json()["email"]["problem"] is None


def test_unsubscribe_page_asks_and_its_button_works(client, db, make_user):
    ann = make_user("Ann")
    url = f"/v1/notifications/unsubscribe?token={mail.unsubscribe_token(ann.id)}"
    r = client.get(url)
    assert r.headers["content-type"].startswith("text/html") and "form-action 'self'" in r.headers["content-security-policy"]
    r = client.post(url, data={"page": "1"})
    assert r.status_code == 200 and "<html" in r.text and "unsubscribed" in r.text
    r = client.post(url, data={"List-Unsubscribe": "One-Click"})
    assert r.headers["content-type"].startswith("text/plain")
    service.update_prefs(db, ann.id, language="fr")
    db.commit()
    assert "désabonner" in client.get(url).text


def test_recent_push_rows_are_not_left_behind(db, make_user, phone):
    ann = make_user("Ann")
    service.deliver(db, ann.id, "feed.follow", "New follower", now=NOW)
    api.process_outbox(db)
    assert db.scalars(select(PushOutbox.status)).all() == ["no_devices"]
