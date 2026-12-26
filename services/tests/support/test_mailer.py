"""The real support mailer (SMTP) and the after-commit delivery of replies to signed-out visitors."""
import types
from datetime import timedelta
from email import message_from_bytes, policy

import pytest

from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.core.sideeffects import SideEffect
from agora.modules.support import delivery, mailer
from agora.modules.support.mailer import FakeMailer, MailNotConfigured, SmtpMailer, set_mailer
from agora.modules.support.models import Ticket
from tests.conftest import auth

MOD = "moderator"
CONTACT = {"email": "locked@example.org", "subject": "Can't sign in", "body": "My passkey device was lost."}


class Smtp:
    """A recording stand-in for smtplib.SMTP / SMTP_SSL."""

    def __init__(self, log, tls=True):
        self.log, self.tls = log, tls

    def __call__(self, host, port, timeout=None, context=None):
        self.log.append(("connect", host, port, context is not None))
        return self

    def quit(self):
        self.log.append(("quit",))

    def ehlo(self):
        pass

    def starttls(self, context=None):
        if not self.tls:
            raise RuntimeError("STARTTLS extension not supported by server.")
        self.log.append(("starttls",))

    def login(self, user, password):
        self.log.append(("login", user))

    def mail(self, addr):
        return 250, b"ok"

    def rcpt(self, addr):
        return 250, b"ok"

    def data(self, raw):
        self.log.append(("send", message_from_bytes(raw, policy=policy.default)))
        return 250, b"queued"


@pytest.fixture(autouse=True)
def _reset():
    set_mailer(None)
    yield
    set_mailer(None)


def test_smtp_mailer_uses_starttls_login_and_a_stable_message_id():
    log: list = []
    m = SmtpMailer("mail.example.org", 587, "user", "pw", "Agora support <help@example.org>", smtp_factory=Smtp(log))
    m.send("a@example.org", "Re: Hello", "Body text", key="msg123")
    kinds = [x[0] for x in log]
    assert kinds == ["connect", "starttls", "login", "send", "quit"]
    msg = log[3][1]
    assert msg["To"] == "a@example.org" and msg["From"] == "Agora support <help@example.org>"
    assert msg["Message-ID"] == "<msg123.support@example.org>" and msg["Auto-Submitted"] == "auto-replied"
    assert msg.get_body(("plain",)).get_content().strip() == "Body text" and "Body text" in msg.get_body(("html",)).get_content()
    again: list = []
    SmtpMailer("mail.example.org", 587, sender="help@example.org", smtp_factory=Smtp(again)).send(
        "a@example.org", "Re: Hello", "Body text", key="msg123")
    assert again[2][1]["Message-ID"] == msg["Message-ID"] and "login" not in [x[0] for x in again]


def test_smtp_mailer_port_465_is_implicit_tls_and_no_tls_is_refused():
    log: list = []
    SmtpMailer("mail.example.org", 465, smtp_ssl_factory=Smtp(log)).send("a@example.org", "s", "b")
    assert log[0] == ("connect", "mail.example.org", 465, True) and "starttls" not in [x[0] for x in log]
    clear: list = []
    with pytest.raises(RuntimeError):
        SmtpMailer("mail.example.org", 587, smtp_factory=Smtp(clear, tls=False)).send("a@example.org", "s", "b")
    assert "send" not in [x[0] for x in clear]  # nothing leaves in clear text


@pytest.mark.parametrize("to", ["a@example.org\nBcc: x@example.org", "A <a@example.org>, b@example.org", "nope", ""])
def test_smtp_mailer_refuses_anything_but_one_plain_address(to):
    with pytest.raises(ValueError):
        SmtpMailer("mail.example.org").build(to, "s", "b")


def test_subject_cannot_inject_headers():
    msg = SmtpMailer("mail.example.org").build("a@example.org", "Re: hi\r\nBcc: x@example.org", "b")
    assert "\n" not in msg["Subject"] and msg["Bcc"] is None


def test_selection_fake_in_dev_smtp_when_configured_refused_in_production(monkeypatch):
    monkeypatch.delenv("AGORA_SMTP_HOST", raising=False)
    assert isinstance(mailer.get_mailer(), FakeMailer) and mailer.can_send()
    set_mailer(None)
    monkeypatch.setattr(mailer, "get_settings", lambda: types.SimpleNamespace(is_production=True))
    with pytest.raises(MailNotConfigured):
        mailer.get_mailer()
    assert mailer.can_send() is False
    monkeypatch.setenv("AGORA_SMTP_HOST", "mail.example.org")
    monkeypatch.setenv("AGORA_SMTP_PORT", "465")
    got = mailer.get_mailer()
    assert isinstance(got, SmtpMailer) and got.port == 465 and mailer.can_send()


def _signed_out_ticket(client, db) -> Ticket:
    assert client.post("/v1/support/contact", json=CONTACT).status_code == 201
    db.expire_all()
    return db.query(Ticket).filter(Ticket.source == "signed_out").one()


def test_reply_in_production_without_smtp_is_refused_and_not_recorded(client, db, make_user, monkeypatch):
    t = _signed_out_ticket(client, db)
    monkeypatch.delenv("AGORA_SMTP_HOST", raising=False)
    monkeypatch.setattr(mailer, "get_settings", lambda: types.SimpleNamespace(is_production=True))
    r = client.post(f"/v1/support/queue/{t.id}/reply", headers=auth(make_user(), MOD), json={"body": "Reset sent."})
    assert r.status_code == 503
    db.expire_all()
    assert db.query(SideEffect).filter(SideEffect.kind == delivery.KIND).count() == 0
    assert db.get(Ticket, t.id).status == "open"


def test_failed_send_is_retried_with_the_same_key_and_payload_holds_no_text(client, db, make_user):
    t = _signed_out_ticket(client, db)
    fake = FakeMailer(fail_with=RuntimeError("smtp down"))
    set_mailer(fake)
    r = client.post(f"/v1/support/queue/{t.id}/reply", headers=auth(make_user(), MOD), json={"body": "Reset sent."})
    assert r.status_code == 200 and fake.sent == []
    db.expire_all()
    row = db.query(SideEffect).filter(SideEffect.kind == delivery.KIND).one()
    assert row.status == "pending" and set(row.payload) == {"ticket_id", "message_id"}
    assert "locked@example.org" not in str(row.payload) and "Reset sent." not in str(row.payload)
    fake.fail_with = None
    db.commit()
    sideeffects.run_pending(db, now=utcnow() + timedelta(hours=2))
    db.commit()
    assert fake.sent == [("locked@example.org", "Re: Can't sign in", "Reset sent.")]
    assert fake.keys == [row.payload["message_id"]]
    db.expire_all()
    assert db.get(SideEffect, row.id).status == "done"


def test_nothing_is_sent_when_the_address_was_erased_before_delivery(client, db, make_user):
    t = _signed_out_ticket(client, db)
    fake = FakeMailer(fail_with=RuntimeError("smtp down"))
    set_mailer(fake)
    client.post(f"/v1/support/queue/{t.id}/reply", headers=auth(make_user(), MOD), json={"body": "Reset sent."})
    db.expire_all()
    db.get(Ticket, t.id).contact_email = None
    db.commit()
    fake.fail_with = None
    sideeffects.run_pending(db, now=utcnow() + timedelta(hours=2))
    assert fake.sent == []


def test_closed_signed_out_tickets_are_purged_after_retention(client, db, make_user, monkeypatch):
    from agora.modules.support import api, service
    from agora.modules.support.models import Message

    t = _signed_out_ticket(client, db)
    member = make_user()
    mine = client.post("/v1/support/tickets", headers=auth(member),
                       json={"category": "bug", "subject": "Search is slow", "body": "Searching people takes ten seconds."}).json()["id"]
    staff = make_user()
    for tid in (t.id, mine):
        client.post(f"/v1/support/queue/{tid}/status", headers=auth(staff, MOD), json={"status": "closed"})
    db.expire_all()
    assert api.purge_signed_out(db, now=utcnow() + timedelta(days=179)) == {"purged": 0}
    assert api.purge_signed_out(db, now=utcnow() + timedelta(days=181)) == {"purged": 1}
    assert db.get(Ticket, t.id) is None and db.query(Message).filter(Message.ticket_id == t.id).count() == 0
    assert db.get(Ticket, mine) is not None  # members' tickets follow account deletion, not this job
    monkeypatch.setenv("AGORA_SUPPORT_SIGNED_OUT_RETENTION_DAYS", "0")
    assert service.signed_out_retention_days() == 1
    assert ("support.purge_signed_out", api.purge_signed_out, 86400) in api.PERIODIC_JOBS


def test_open_signed_out_ticket_is_never_purged(client, db):
    from agora.modules.support import api

    t = _signed_out_ticket(client, db)
    assert api.purge_signed_out(db, now=utcnow() + timedelta(days=4000)) == {"purged": 0}
    assert db.get(Ticket, t.id) is not None
