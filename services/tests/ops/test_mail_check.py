"""python -m agora.ops.mail_check: one test message per sender, each result reported."""
import types

import pytest

from agora import smtp
from agora.modules.notifications import emailer
from agora.modules.support import mailer as support
from agora.modules.waitlist import mailer as waitlist
from agora.ops import mail_check

TO = "op@example.org"


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    def clear():
        emailer.set_email_sender(None)
        support.set_mailer(None)
        waitlist.set_sender(None)

    monkeypatch.delenv("AGORA_SMTP_HOST", raising=False)
    clear()
    yield
    clear()


@pytest.fixture
def relay(monkeypatch):
    sent: list = []
    monkeypatch.setenv("AGORA_SMTP_HOST", "mail.example.org")
    monkeypatch.setenv("AGORA_SMTP_PORT", "465")
    monkeypatch.setenv("AGORA_SMTP_PASSWORD", "hunter2")
    monkeypatch.setattr(smtp.Relay, "send", lambda self, msg, to, hand_off=None: sent.append((self.port, str(msg["Subject"]), to)))
    return sent


def test_each_sender_is_tried_and_reported(relay, monkeypatch, capsys):
    monkeypatch.setenv("AGORA_WAITLIST_EMAIL", "smtp")
    assert mail_check.main(["--to", TO]) == 0
    assert [(p, s.split(": ")[1], t) for p, s, t in relay] == [(465, "notifications", TO), (465, "support", TO), (465, "waitlist", TO)]
    out = capsys.readouterr().out
    assert "implicit TLS" in out and out.count(" sent") == 3 and "hunter2" not in out and TO not in out


def test_a_failure_does_not_stop_the_others_and_sets_the_exit_status(relay, monkeypatch, capsys):
    def refuse(self, msg, to, hand_off=None):
        raise smtp.NotSent(stage="connect/SMTPNotSupportedError")

    monkeypatch.setattr(smtp.Relay, "send", refuse)
    assert mail_check.main(["--to", TO]) == 1
    out = capsys.readouterr().out
    assert out.count("failed: NotSent connect/SMTPNotSupportedError") == 2 and "waitlist       skipped" in out


def test_nothing_configured_is_never_a_success(monkeypatch, capsys):
    assert mail_check.main(["--to", TO]) == 1 and "nothing leaves" in capsys.readouterr().out
    emailer.set_email_sender(None)
    support.set_mailer(None)
    production = lambda: types.SimpleNamespace(is_production=True)
    monkeypatch.setattr(emailer, "get_settings", production)
    monkeypatch.setattr(support, "get_settings", production)
    assert mail_check.main(["--to", TO]) == 1
    assert capsys.readouterr().out.count("failed: AGORA_SMTP_HOST is not set") == 2


@pytest.mark.parametrize("to", ["nope", "A <a@example.org>", "a@example.org,b@example.org"])
def test_only_one_plain_address(to):
    with pytest.raises(SystemExit):
        mail_check.main(["--to", to])
