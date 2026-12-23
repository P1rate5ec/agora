"""One TLS-only relay for every sender; production without a relay never counts a message as sent; staff can see it."""
from __future__ import annotations

import json
import re
import types
from datetime import timedelta
from email import message_from_bytes, policy
from pathlib import Path

import pytest
from sqlalchemy import select

from agora import smtp
from agora.core.ids import utcnow
from agora.modules.notifications import emailer, mail, service
from agora.modules.notifications.models import EmailOutbox
from agora.modules.support.mailer import SmtpMailer
from agora.modules.waitlist import mailer as waitlist
from tests.conftest import auth

INFRA = Path(__file__).resolve().parents[3] / "infra"


class Smtp:
    def __init__(self, log, offers_tls=True):
        self.log, self.offers_tls = log, offers_tls

    def __call__(self, host, port, timeout=None, context=None):
        self.log.append(("connect", port, "implicit" if context else "plain"))
        return self

    def ehlo(self):
        return 250, b"ok"

    def starttls(self, context=None):
        if not self.offers_tls:
            raise RuntimeError("STARTTLS extension not supported by server.")
        self.log.append(("starttls",))

    def login(self, user, password):
        self.log.append(("login", user))

    def mail(self, addr):
        return 250, b"ok"

    def rcpt(self, addr):
        self.log.append(("rcpt", addr))
        return 250, b"ok"

    def data(self, raw):
        self.log.append(("data", message_from_bytes(raw, policy=policy.default)))
        return 250, b"queued"

    def quit(self):
        pass

    def close(self):
        pass


def _senders(port, fake):
    kw = {"smtp_factory": fake, "smtp_ssl_factory": fake}
    n = emailer.SmtpEmailSender("mail.example.org", port, "u", "p", "Agora <a@example.org>", **kw)
    s = SmtpMailer("mail.example.org", port, "u", "p", "Agora <a@example.org>", **kw)
    w = waitlist.SmtpSender("mail.example.org", port, "u", "p", "Agora <a@example.org>", **kw)
    return {"notifications": lambda: n.send(emailer.Email("m@example.org", "S", "T")),
            "support": lambda: s.send("m@example.org", "S", "T"),
            "waitlist": lambda: w.send(waitlist.Mail("m@example.org", "S", "T"))}


@pytest.mark.parametrize("who", ["notifications", "support", "waitlist"])
def test_every_sender_follows_the_same_port_rule(who):
    log: list = []
    _senders(465, Smtp(log))[who]()
    assert log[0] == ("connect", 465, "implicit") and ("starttls",) not in log and log[-1][0] == "data"
    log = []
    _senders(587, Smtp(log))[who]()
    assert [x[0] for x in log] == ["connect", "starttls", "login", "rcpt", "data"] and log[0][2] == "plain"
    log = []
    with pytest.raises(smtp.NotSent):
        _senders(2525, Smtp(log, offers_tls=False))[who]()
    assert [x[0] for x in log] == ["connect"]  # no login, no content in clear text


@pytest.fixture
def production_without_relay(monkeypatch):
    monkeypatch.delenv("AGORA_SMTP_HOST", raising=False)
    monkeypatch.setattr(emailer, "get_settings", lambda: types.SimpleNamespace(is_production=True))
    emailer.set_email_sender(None)
    yield
    emailer.set_email_sender(None)


def test_production_without_a_relay_keeps_the_notice_and_tells_staff(client, db, make_user, production_without_relay):
    ann, admin, mod = make_user("Ann"), make_user("Admin"), make_user("Mod")
    service.deliver(db, ann.id, "security.new_sign_in", "New sign-in")
    db.commit()
    row = db.scalars(select(EmailOutbox)).one()
    assert row.status == "pending" and row.last_error == "MailNotConfigured"
    for h in range(1, 40):  # far beyond the usual six attempts
        mail.process_email_outbox(db, now=utcnow() + timedelta(hours=h))
    db.commit()
    db.refresh(row)
    assert row.status == "pending"
    h = client.get("/v1/notifications/mail-health", headers=auth(admin, "admin"))
    assert h.status_code == 200 and ann.email not in h.text
    assert h.json()["relay"] == "none" and h.json()["ok"] is False and h.json()["retrying"] == 1
    assert client.get("/v1/notifications/mail-health", headers=auth(mod, "moderator")).status_code == 403
    assert client.get("/v1/notifications/mail-health", headers=auth(ann)).status_code == 403
    fake = emailer.FakeEmailSender()  # the operator sets the relay: the notice leaves
    emailer.set_email_sender(fake)
    assert mail.process_email_outbox(db, now=utcnow() + timedelta(hours=41))["sent"] == 1 and len(fake.sent) == 1


def test_given_up_after_three_days_and_reported_as_failed(db, make_user, production_without_relay):
    ann = make_user("Ann")
    service.deliver(db, ann.id, "security.new_sign_in", "New sign-in")
    row = db.scalars(select(EmailOutbox)).one()
    for h in range(1, 90):
        mail.process_email_outbox(db, now=utcnow() + timedelta(hours=h))
    db.refresh(row)
    assert row.status == "failed" and mail.health(db)["failed_7d"] == 1


def test_a_refused_message_is_given_up_after_the_usual_attempts(db, make_user):
    fake = emailer.FakeEmailSender()
    fake.fail_with = smtp.Refused(550, "recipient")
    emailer.set_email_sender(fake)
    try:
        service.deliver(db, make_user("Ann").id, "security.x", "Alert")
        for h in range(1, 12):
            mail.process_email_outbox(db, now=utcnow() + timedelta(hours=h))
        row = db.scalars(select(EmailOutbox)).one()
        assert row.status == "failed" and row.attempts == mail.MAX_ATTEMPTS and row.last_error == "Refused recipient: 550"
    finally:
        emailer.set_email_sender(None)


def test_infra_follows_the_port_rule():
    server = json.loads((INFRA / "keycloak" / "agora-realm.json").read_text())["smtpServer"]
    assert server["ssl"] == "${SMTP_SSL:false}" and server["starttls"] == "${SMTP_STARTTLS:true}"
    compose = (INFRA / "docker-compose.yml").read_text()
    assert re.search(r'"\$\$SMTP_PORT" = 465 \]; then export SMTP_SSL=true SMTP_STARTTLS=false; else export SMTP_SSL=false '
                     r'SMTP_STARTTLS=true; fi; exec /opt/keycloak/bin/kc\.sh "\$\$@"', compose)
    assert "\n      SETTING_EMAIL_USE_TLS:" not in compose  # it would override the rule below
    code = re.search(r"ZULIP_CUSTOM_SETTINGS: '(.*)'\n", compose).group(1)
    for port, implicit in (("465", True), ("587", False), ("2525", False)):
        ns: dict = {}
        exec(code.replace("\\n", "\n").replace("${SMTP_PORT:-587}", port), ns)  # noqa: S102 - our own settings line
        assert (ns["EMAIL_USE_SSL"], ns["EMAIL_USE_TLS"]) == (implicit, not implicit)
