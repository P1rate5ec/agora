"""Outgoing e-mail behind a small client: SMTP over TLS when AGORA_SMTP_HOST is set (`agora/smtp.py`, shared with the
support and waitlist mail: implicit TLS on port 465, STARTTLS elsewhere). Without it a fake records, in development and
tests only: in production `get_email_sender()` raises `MailNotConfigured`, so a notice is never counted as sent when
nothing left (mail.py keeps it queued and staff see it, `GET /v1/notifications/mail-health`).

Env: AGORA_SMTP_HOST, AGORA_SMTP_PORT (default 587), AGORA_SMTP_USER, AGORA_SMTP_PASSWORD, AGORA_SMTP_FROM
(default "Agora <no-reply@localhost>"). Messages are plain text with an HTML version made from it (agora/mailhtml.py). Nothing here touches the network in tests or dev.
"""
from __future__ import annotations

import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage as _Mime
from email.utils import formatdate, make_msgid
from typing import Any

from agora.core.config import get_settings
from agora.mailhtml import add_html
from agora.smtp import MailNotConfigured, Relay, relay_settings

DEFAULT_FROM = "Agora <no-reply@localhost>"


@dataclass
class Email:
    to: str
    subject: str
    text: str
    headers: dict[str, str] = field(default_factory=dict)  # e.g. List-Unsubscribe
    # Idempotency key (the outbox row id): becomes a stable Message-ID, so a resend after a crash is the same
    # message to receiving servers and mail clients (which de-duplicate by Message-ID) rather than a second one.
    idempotency_key: str = ""
    lang: str = "en"  # language of the HTML version (screen readers)


class EmailSender:
    name = "base"

    def send(self, email: Email) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class FakeEmailSender(EmailSender):
    """Default when SMTP is not configured: keeps messages in memory (tests read `sent`)."""

    name = "fake"

    def __init__(self) -> None:
        self.sent: list[Email] = []
        self.fail_with: Exception | None = None  # tests: make the next sends raise

    def send(self, email: Email) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(email)


class SmtpEmailSender(EmailSender):
    """SMTP submission over TLS (`agora.smtp.Relay`). Login only when a user is set."""

    name = "smtp"

    def __init__(self, host: str, port: int = 587, user: str = "", password: str = "",
                 sender: str = DEFAULT_FROM, timeout: float = 15.0,
                 smtp_factory: Any = smtplib.SMTP, smtp_ssl_factory: Any = smtplib.SMTP_SSL) -> None:
        self.host, self.port, self.user, self.password = host, port, user, password
        self.sender, self.timeout = sender, timeout
        self.smtp_factory, self.smtp_ssl_factory = smtp_factory, smtp_ssl_factory

    def build(self, email: Email) -> _Mime:
        msg = _Mime()
        msg["From"] = self.sender
        msg["To"] = email.to
        msg["Subject"] = email.subject
        msg["Date"] = formatdate(localtime=False)
        domain = self.sender.rsplit("@", 1)[-1].strip(">") or "localhost"
        key = "".join(c for c in email.idempotency_key if c.isalnum() or c in "-.")[:64]
        msg["Message-ID"] = f"<{key}.notifications@{domain}>" if key else make_msgid(domain=domain)
        for k, v in email.headers.items():
            msg[k] = v
        return add_html(msg, email.text, email.lang)

    def send(self, email: Email) -> None:
        Relay(self.host, self.port, self.user, self.password, self.timeout, self.smtp_factory,
              self.smtp_ssl_factory).send(self.build(email), email.to)


_sender: EmailSender | None = None


def set_email_sender(sender: EmailSender | None) -> None:
    """Override (tests). None resets to the env-based default."""
    global _sender
    _sender = sender


def _from_env() -> EmailSender:
    r = relay_settings()
    if not r.host:
        if get_settings().is_production:
            raise MailNotConfigured("AGORA_SMTP_HOST is not set: notifications cannot be e-mailed")
        return FakeEmailSender()
    return SmtpEmailSender(r.host, r.port, r.user, r.password, r.sender or DEFAULT_FROM)


def get_email_sender() -> EmailSender:
    """The sender in use. Raises `MailNotConfigured` in production without a mail relay."""
    global _sender
    if _sender is None:
        _sender = _from_env()
    return _sender
