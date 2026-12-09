"""Outgoing waitlist e-mail behind a small client. Default: a fake that records (tests, dev). The real sender is SMTP
with STARTTLS, used only when AGORA_WAITLIST_EMAIL=smtp AND AGORA_SMTP_HOST is set (the same AGORA_SMTP_* settings
as the notifications e-mail, so operators configure one relay). Nothing here touches the network in tests or dev.

Why not the notifications e-mail outbox: it is keyed by member id and looks the address up at send time; waitlist
addresses belong to people who are not members, and notifications.api offers no send-to-address function.
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .config import real_email, waitlist_settings

log = logging.getLogger("agora.waitlist")


@dataclass
class Mail:
    to: str
    subject: str
    text: str
    headers: dict[str, str] = field(default_factory=dict)


class Sender:
    name = "base"

    def send(self, mail: Mail) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class FakeSender(Sender):
    """Keeps messages in memory; never sends. `fail_with` makes the next sends raise (tests)."""

    name = "fake"

    def __init__(self) -> None:
        self.sent: list[Mail] = []
        self.fail_with: Exception | None = None

    def send(self, mail: Mail) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(mail)
        log.info("waitlist e-mail recorded by the fake sender (not sent)")  # never the address or the body


class SmtpSender(Sender):
    name = "smtp"

    def __init__(self, host: str, port: int = 587, user: str = "", password: str = "",
                 sender: str = "Agora <no-reply@localhost>", timeout: float = 15.0, smtp_factory=smtplib.SMTP) -> None:
        self.host, self.port, self.user, self.password = host, port, user, password
        self.sender, self.timeout, self.smtp_factory = sender, timeout, smtp_factory

    def build(self, mail: Mail) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = mail.to
        msg["Subject"] = mail.subject
        msg["Date"] = formatdate(localtime=False)
        msg["Message-ID"] = make_msgid(domain=self.sender.rsplit("@", 1)[-1].strip(">") or "localhost")
        for k, v in mail.headers.items():
            msg[k] = v
        msg.set_content(mail.text)
        return msg

    def send(self, mail: Mail) -> None:
        with self.smtp_factory(self.host, self.port, timeout=self.timeout) as s:
            s.ehlo()
            s.starttls(context=ssl.create_default_context())
            s.ehlo()
            if self.user:
                s.login(self.user, self.password)
            s.send_message(self.build(mail))


_sender: Sender | None = None


def set_sender(sender: Sender | None) -> None:
    """Override (tests). None resets to the default chosen from the environment."""
    global _sender
    _sender = sender


def _from_env() -> Sender:
    if not real_email(waitlist_settings()):
        return FakeSender()
    return SmtpSender(os.environ["AGORA_SMTP_HOST"].strip(), int(os.environ.get("AGORA_SMTP_PORT", "587") or 587),
                      os.environ.get("AGORA_SMTP_USER", ""), os.environ.get("AGORA_SMTP_PASSWORD", ""),
                      os.environ.get("AGORA_SMTP_FROM", "") or "Agora <no-reply@localhost>")


def get_sender() -> Sender:
    global _sender
    if _sender is None:
        _sender = _from_env()
    return _sender
