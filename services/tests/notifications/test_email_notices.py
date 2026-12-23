"""E-mail at once about a connect request, an acceptance, a group invitation or decision, or an interview."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core.ids import utcnow
from agora.core.notify import notify
from agora.modules.notifications import emailer, mail, notices, service
from agora.modules.notifications.models import (
    EmailNotice,
    EmailOutbox,
    NotificationItem,
    NotificationPreference,
)
from agora.modules.requests import service as requests
from tests.conftest import auth

SOON = notices.HOLD + timedelta(minutes=1)


@pytest.fixture
def outbox():
    f = emailer.FakeEmailSender()
    emailer.set_email_sender(f)
    yield f
    emailer.set_email_sender(None)


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("AGORA_NOTIFY_EMAIL_DEFAULT", "on")


def _run(db, after=SOON):
    db.commit()
    stats = mail.process_email_outbox(db, now=utcnow() + after)
    db.commit()
    return stats


def _ask(db, frm, to, note=""):
    req = requests.create_request(db, frm.id, to.id, note)
    db.commit()
    return req


# ---- the default ------------------------------------------------------------------------------------------

def test_shipped_default_is_off(db, make_user, outbox, monkeypatch):
    monkeypatch.delenv("AGORA_NOTIFY_EMAIL_DEFAULT", raising=False)
    ann, bo = make_user("Ann"), make_user("Bo")
    _ask(db, bo, ann)
    _run(db)
    assert outbox.sent == [] and db.scalars(select(EmailNotice)).all() == []


def test_default_on_reaches_a_member_without_a_preferences_row(db, make_user, outbox, on):
    ann, bo = make_user("Ann"), make_user("Bo")
    assert db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == ann.id)) is None
    _ask(db, bo, ann, "a private note about my grant")
    assert _run(db, timedelta(minutes=1))["sent"] == 0  # held: Ann may be in the app
    assert _run(db)["sent"] == 1
    m = outbox.sent[0]
    assert m.to == ann.email and "Bo would like to connect with you." in m.text
    assert "Bo" not in m.subject and "private note" not in m.text  # nobody named on a lock screen, no note at all
    assert "/notifications" in m.text and "/v1/notifications/unsubscribe?token=" in m.text
    assert m.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click" and "token=" in m.headers["List-Unsubscribe"]
    assert db.scalars(select(EmailNotice)).all() == []  # nothing kept
    assert db.scalars(select(EmailOutbox)).one().text == ""  # the stored row never holds a name


@pytest.mark.parametrize("default,choice,sent", [("on", False, 0), ("off", True, 1)])
def test_the_members_own_choice_wins(db, make_user, outbox, monkeypatch, default, choice, sent):
    monkeypatch.setenv("AGORA_NOTIFY_EMAIL_DEFAULT", default)
    ann, bo = make_user("Ann"), make_user("Bo")
    service.update_prefs(db, ann.id, kinds={"connect_request": {"email": choice}})
    _ask(db, bo, ann)
    _run(db)
    assert len(outbox.sent) == sent


def test_other_kinds_are_never_mailed_at_once(db, make_user, outbox, on):
    ann = make_user("Ann")
    service.update_prefs(db, ann.id, kinds={"*": {"email": True}})
    for kind in ("chat.message", "feed.mention", "support.reply"):
        notify(db, ann.id, kind, "x", "y")
    _run(db)
    assert outbox.sent == []


# ---- real flows -------------------------------------------------------------------------------------------

def test_acceptance_invite_and_decision_name_no_group(client, db, make_user, outbox, on):
    ann, bo, cy = make_user("Ann"), make_user("Bo"), make_user("Cy")
    req = _ask(db, ann, bo)
    requests.accept(db, req.id, bo.id)
    db.commit()
    g = client.post("/v1/groups", headers=auth(bo), json={"name": "Secret Vaccine Trial"}).json()
    assert client.post(f"/v1/groups/{g['id']}/invites", headers=auth(bo), json={"user_id": ann.id}).status_code in (200, 201)
    j = client.post(f"/v1/groups/{g['id']}/join-requests", headers=auth(cy), json={"note": "hi"}).json()
    assert client.post(f"/v1/groups/{g['id']}/join-requests/{j['id']}/approve", headers=auth(bo)).status_code == 200
    _run(db)
    by = {m.to: m for m in outbox.sent}
    assert "You are now connected with Bo." in by[ann.email].text and "Bo invited you to a group." in by[ann.email].text
    assert by[ann.email].subject.startswith("2 new things")
    assert "Your request to join a group was approved." in by[cy.email].text
    assert all("Vaccine" not in m.text + m.subject for m in outbox.sent)


def test_many_events_become_one_mail_and_then_wait(db, make_user, outbox, on):
    ann = make_user("Ann")
    for i in range(12):
        _ask(db, make_user(f"Asker{i}"), ann)
    _run(db)
    assert len(outbox.sent) == 1 and outbox.sent[0].subject.startswith("12 ")
    assert "...and 2 more." in outbox.sent[0].text
    _ask(db, make_user("Late"), ann)
    _run(db, SOON * 2)
    assert len(outbox.sent) == 1  # at most one per GAP
    _run(db, notices.GAP + SOON * 2)
    assert len(outbox.sent) == 2 and "Late would like" in outbox.sent[1].text and "Asker" not in outbox.sent[1].text


# ---- already seen or dealt with --------------------------------------------------------------------------

def _read_item(client, db, ann, req):
    item = db.scalars(select(NotificationItem).where(NotificationItem.user_id == ann.id)).one()
    client.post(f"/v1/notifications/{item.id}/read", headers=auth(ann))


def _open_list(client, db, ann, req):
    assert client.get("/v1/notifications", headers=auth(ann)).json()["unread_count"] == 1


def _decline(client, db, ann, req):
    requests.decline(db, req.id, ann.id)


@pytest.mark.parametrize("act", [_read_item, _open_list, _decline])
def test_nothing_is_mailed_about_what_was_seen_in_the_app(client, db, make_user, outbox, on, act):
    ann, bo = make_user("Ann"), make_user("Bo")
    req = _ask(db, bo, ann)
    act(client, db, ann, req)
    db.commit()
    db.expire_all()
    assert _run(db)["skipped"] == 1 and outbox.sent == []
    assert db.scalars(select(EmailNotice)).all() == []


def test_the_unread_badge_is_not_seeing(client, db, make_user, outbox, on):
    ann, bo = make_user("Ann"), make_user("Bo")
    _ask(db, bo, ann)
    client.get("/v1/notifications/unread-count", headers=auth(ann))
    _run(db)
    assert len(outbox.sent) == 1


# ---- rules at send time ----------------------------------------------------------------------------------

@pytest.mark.parametrize("state", ["blocked", "blocked_by", "actor_banned", "recipient_banned", "unsubscribed",
                                   "paused", "switched_off"])
def test_rules_are_read_again_when_it_is_sent(db, make_user, outbox, on, state):
    from agora.modules.moderation import service as moderation

    ann, bo = make_user("Ann"), make_user("Bo")
    notify(db, ann.id, "group_invite", "Invitation", "", {"invited_by": bo.id})
    if state == "blocked":
        moderation.block(db, ann.id, bo.id)
    elif state == "blocked_by":
        moderation.block(db, bo.id, ann.id)
    elif state.endswith("banned"):
        (bo if state == "actor_banned" else ann).status = "banned"
    elif state == "unsubscribed":
        service.unsubscribe(db, ann.id)
    elif state == "paused":
        service.set_pause(db, ann.id, "24h")
    else:
        service.update_prefs(db, ann.id, kinds={"group_invite": {"email": False}})
    _run(db)
    assert outbox.sent == []
    _run(db, timedelta(hours=30))
    assert outbox.sent == []  # dropped for good


def test_quiet_hours_move_the_mail_to_their_end(db, make_user, outbox, on):
    ann, bo = make_user("Ann"), make_user("Bo")
    now = utcnow()
    start, end = (now - timedelta(hours=1)).strftime("%H:%M"), (now + timedelta(hours=5)).strftime("%H:%M")
    _ask(db, bo, ann)  # queued before the member set quiet hours: checked again at send time
    service.update_prefs(db, ann.id, quiet_start=start, quiet_end=end, timezone_name="UTC")
    _run(db)
    row = db.scalars(select(EmailOutbox)).one()
    assert outbox.sent == [] and row.status == "pending" and row.attempts == 0
    _run(db, timedelta(hours=5, minutes=2))
    assert len(outbox.sent) == 1


def test_a_name_the_recipient_may_not_see_or_that_is_a_link_is_not_repeated(db, make_user, outbox, on):
    ann = make_user("Ann")
    _ask(db, make_user("Win at evil.example/prize"), ann)
    _run(db)
    assert "Someone would like to connect with you." in outbox.sent[0].text and "evil" not in outbox.sent[0].text
    assert notices.shown_name("Zoë\r\nBcc: x") == "Zoë Bcc: x" and notices.shown_name("Dr. J. Smith") == "Dr. J. Smith"


def test_language(client, db, make_user, outbox, on):
    ann, bo, cy, di = make_user("Ann"), make_user("Bo"), make_user("Cy"), make_user("Di")
    assert client.put("/v1/notifications/preferences", headers=auth(ann), json={"language": "fr"}).json()["language"] == "fr"
    assert client.put("/v1/notifications/preferences", headers=auth(ann), json={"language": "de"}).status_code == 422
    client.put("/v1/notifications/preferences", headers=auth(bo), json={"language": "en"})
    for who in (ann, bo, cy):
        _ask(db, di, who)
    _run(db)
    by = {m.to: m.text for m in outbox.sent}
    assert "Di aimerait entrer en contact avec vous." in by[ann.email] and "would like" not in by[ann.email]
    assert "would like" in by[bo.email] and "aimerait" not in by[bo.email]
    assert "would like" in by[cy.email] and "aimerait" in by[cy.email]  # never said: both


def test_every_kind_has_words_in_both_languages():
    for lang in notices.LANGS:
        assert set(notices._LINES[lang]) == set(notices.EMAIL_KINDS)
        assert set(notices._SUBJECTS[lang]) == {*notices.EMAIL_KINDS, "many"}


# ---- the settings API ------------------------------------------------------------------------------------

def test_an_older_app_does_not_erase_the_email_choice(client, db, make_user):
    ann = make_user("Ann")
    client.put("/v1/notifications/preferences", headers=auth(ann), json={"kinds": {"connect_request": {"email": True}}})
    r = client.put("/v1/notifications/preferences", headers=auth(ann), json={
        "kinds": {"connect_request": {"in_app": True, "push": False, "email_digest": False}}}).json()
    assert r["kinds"]["connect_request"] == {"email": True, "in_app": True, "push": False, "email_digest": False}


def test_preferences_and_controls_tell_the_default_and_the_kinds(client, db, make_user, monkeypatch):
    ann = make_user("Ann")
    monkeypatch.setenv("AGORA_NOTIFY_EMAIL_DEFAULT", "on")
    p = client.get("/v1/notifications/preferences", headers=auth(ann)).json()
    assert p["defaults"]["email"] is True and p["email_kinds"] == list(notices.EMAIL_KINDS) and p["language"] is None
    client.put("/v1/notifications/preferences", headers=auth(ann), json={"kinds": {"group_invite": {"email": False}}})
    c = client.get("/v1/notifications/controls", headers=auth(ann)).json()
    assert "connect_request" in c["email"]["notice_kinds"] and "group_invite" not in c["email"]["notice_kinds"]
    db.expire_all()
    client.post(f"/v1/notifications/unsubscribe?token={mail.unsubscribe_token(ann.id)}")
    assert client.get("/v1/notifications/controls", headers=auth(ann)).json()["email"]["notice_kinds"] == []
    monkeypatch.setenv("AGORA_NOTIFY_EMAIL_DEFAULT", "off")
    assert client.get("/v1/notifications/preferences", headers=auth(ann)).json()["defaults"]["email"] is False


def test_deleting_the_account_forgets_waiting_notices(db, make_user, on):
    ann, bo = make_user("Ann"), make_user("Bo")
    _ask(db, bo, ann)
    service.purge_user(db, ann.id)
    assert db.scalars(select(EmailNotice)).all() == []
