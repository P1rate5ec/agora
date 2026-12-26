"""Outgoing waitlist e-mail behind a small client. Default: a fake that records (tests, dev). The real sender is SMTP,
used only when AGORA_WAITLIST_EMAIL=smtp AND AGORA_SMTP_HOST is set (the same AGORA_SMTP_* settings as the
notifications e-mail, so operators configure one relay). Nothing here touches the network in tests or dev.

The connection itself is the shared TLS-only one (`agora/smtp.py`: implicit TLS on port 465, STARTTLS on any other port,
refused by the server = nothing is sent).

Failures say whether the message may have reached the relay, so the job can keep the at-most-one promise:
- `NotSent`: certainly not accepted (connection, TLS, login, sender refused, a 4xx answer): try again later.
- `Refused`: the relay permanently refused the recipient or the message (5xx): nothing delivered; do not retry.
- `MaybeSent`: the connection failed while or after the content was transmitted: the relay may have accepted it.
`hand_off` is called exactly once, after the recipient was accepted and right before DATA; if it returns False
nothing is sent (`NotSent`). Exception messages carry a stage and a code only, never an address or reply text.

Why not the notifications e-mail outbox: it is keyed by member id and looks the address up at send time; waitlist
addresses belong to people who are not members, and notifications.api offers no send-to-address function.
"""
from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from typing import Any

from agora.mailhtml import add_html
from agora.smtp import (  # noqa: F401 - the names the jobs use
    HandOff,
    MaybeSent,
    NotSent,
    NotSentToRecipient,
    Refused,
    Relay,
    SendError,
    relay_settings,
)

from .config import real_email, smtp_port, waitlist_settings

log = logging.getLogger("agora.waitlist")
DEFAULT_FROM = "Agora <no-reply@localhost>"  # development only; production refuses it (config.mail_problems)


@dataclass
class Mail:
    to: str
    subject: str
    text: str
    headers: dict[str, str] = field(default_factory=dict)


class Sender:
    name = "base"

    def send(self, mail: Mail, hand_off: HandOff | None = None) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class FakeSender(Sender):
    """Keeps messages in memory; never sends. Tests: `fail_with` raises before the hand-off (nothing reached the
    relay), `fail_after_hand_off` raises after it (the relay may have the message)."""

    name = "fake"

    def __init__(self) -> None:
        self.sent: list[Mail] = []
        self.fail_with: Exception | None = None
        self.fail_after_hand_off: Exception | None = None

    def send(self, mail: Mail, hand_off: HandOff | None = None) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        if hand_off is not None and not hand_off():
            raise NotSent(stage="hand-off")
        if self.fail_after_hand_off is not None:
            raise self.fail_after_hand_off
        self.sent.append(mail)
        log.info("waitlist e-mail recorded by the fake sender (not sent)")  # never the address or the body


class SmtpSender(Sender):
    name = "smtp"

    def __init__(self, host: str, port: int = 587, user: str = "", password: str = "", sender: str = DEFAULT_FROM,
                 timeout: float = 15.0, smtp_factory: Any = smtplib.SMTP, smtp_ssl_factory: Any = smtplib.SMTP_SSL) -> None:
        self.host, self.port, self.user, self.password = host, port, user, password
        self.sender, self.timeout = sender, timeout
        self.smtp_factory, self.smtp_ssl_factory = smtp_factory, smtp_ssl_factory

    @property
    def envelope_from(self) -> str:
        return parseaddr(self.sender)[1]

    def build(self, mail: Mail) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = mail.to
        msg["Subject"] = mail.subject
        msg["Date"] = formatdate(localtime=False)
        msg["Message-ID"] = make_msgid(domain=self.envelope_from.rsplit("@", 1)[-1] or "localhost")
        for k, v in mail.headers.items():
            msg[k] = v
        return add_html(msg, mail.text)

    def send(self, mail: Mail, hand_off: HandOff | None = None) -> None:
        Relay(self.host, self.port, self.user, self.password, self.timeout, self.smtp_factory,
              self.smtp_ssl_factory).send(self.build(mail), mail.to, hand_off)


_sender: Sender | None = None


def set_sender(sender: Sender | None) -> None:
    """Override (tests). None resets to the default chosen from the environment."""
    global _sender
    _sender = sender


def _from_env() -> Sender:
    if not real_email(waitlist_settings()):
        return FakeSender()
    r = relay_settings()
    return SmtpSender(r.host, smtp_port() or 587, r.user, r.password, r.sender or DEFAULT_FROM)


def get_sender() -> Sender:
    global _sender
    if _sender is None:
        _sender = _from_env()
    return _sender
