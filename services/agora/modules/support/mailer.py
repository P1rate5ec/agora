"""Outgoing e-mail for replies to signed-out support tickets.

- Tests and development: `FakeMailer` records messages and sends nothing.
- With the operator's SMTP server configured (`AGORA_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_FROM`: the same
  settings as Agora's other mail), `SmtpMailer` submits over TLS (STARTTLS on 587, implicit TLS on 465; a server
  that offers neither is refused, the reply is never sent in clear text).
- Production without SMTP: `get_mailer()` raises `MailNotConfigured`, so a reply is never silently "sent" to the fake.

The reply is delivered by a side effect after the staff reply is committed (`delivery.py`), retried on failure. The
Message-ID is derived from the reply's id, so a retry is the same message to the receiving server. No address,
subject or body is ever logged.
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from typing import Any, Protocol

from agora.core.config import get_settings

log = logging.getLogger("agora.support")
DEFAULT_FROM = "Agora support <no-reply@localhost>"


class MailNotConfigured(RuntimeError):
    """Production has no SMTP server configured: support e-mail cannot be sent."""


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str, key: str = "") -> None: ...


@dataclass
class FakeMailer:
    sent: list[tuple[str, str, str]] = field(default_factory=list)
    keys: list[str] = field(default_factory=list)
    fail_with: Exception | None = None  # tests: make sends raise

    def send(self, to: str, subject: str, body: str, key: str = "") -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append((to, subject, body))
        self.keys.append(key)
        log.info("support email recorded (fake mailer, not sent)")  # no address or body in logs


def clean_header(value: str, limit: int = 200) -> str:
    """One header line: no CR/LF or other control characters (header injection), bounded length."""
    return "".join(c for c in value if c.isprintable()).strip()[:limit]


class SmtpMailer:
    def __init__(self, host: str, port: int = 587, user: str = "", password: str = "", sender: str = DEFAULT_FROM,
                 timeout: float = 15.0, smtp_factory: Any = smtplib.SMTP, smtp_ssl_factory: Any = smtplib.SMTP_SSL) -> None:
        self.host, self.port, self.user, self.password = host, port, user, password
        self.sender, self.timeout = sender, timeout
        self.smtp_factory, self.smtp_ssl_factory = smtp_factory, smtp_ssl_factory

    def build(self, to: str, subject: str, body: str, key: str = "") -> EmailMessage:
        addr = parseaddr(to)[1]
        if not addr or "@" not in addr or addr != to.strip() or any(c in to for c in "\r\n"):
            raise ValueError("not a single plain e-mail address")
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = addr
        msg["Subject"] = clean_header(subject) or "Agora support"
        msg["Date"] = formatdate(localtime=False)
        domain = parseaddr(self.sender)[1].rsplit("@", 1)[-1] or "localhost"
        safe = "".join(c for c in key if c.isalnum() or c in "-.")[:64]
        msg["Message-ID"] = f"<{safe}.support@{domain}>" if safe else make_msgid(domain=domain)
        msg["Auto-Submitted"] = "auto-replied"  # auto-responders must not answer this
        msg.set_content(body)
        return msg

    def send(self, to: str, subject: str, body: str, key: str = "") -> None:
        msg = self.build(to, subject, body, key)
        ctx = ssl.create_default_context()
        if self.port == 465:
            conn = self.smtp_ssl_factory(self.host, self.port, timeout=self.timeout, context=ctx)
        else:
            conn = self.smtp_factory(self.host, self.port, timeout=self.timeout)
        with conn as s:
            s.ehlo()
            if self.port != 465:
                s.starttls(context=ctx)  # raises when the server does not offer it: never in clear text
                s.ehlo()
            if self.user:
                s.login(self.user, self.password)
            s.send_message(msg)


_mailer: Mailer | None = None


def _from_env() -> Mailer:
    host = os.environ.get("AGORA_SMTP_HOST", "").strip()
    if not host:
        if get_settings().is_production:
            raise MailNotConfigured("AGORA_SMTP_HOST is not set: replies to signed-out support tickets cannot be sent")
        return FakeMailer()
    try:
        port = int(os.environ.get("AGORA_SMTP_PORT", "") or 587)
    except ValueError:
        port = 587
    return SmtpMailer(host, port, os.environ.get("AGORA_SMTP_USER", ""), os.environ.get("AGORA_SMTP_PASSWORD", ""),
                      os.environ.get("AGORA_SMTP_FROM", "").strip() or DEFAULT_FROM)


def can_send() -> bool:
    """False only in production without an SMTP server (and no override)."""
    try:
        get_mailer()
    except MailNotConfigured:
        return False
    return True


def get_mailer() -> Mailer:
    global _mailer
    if _mailer is None:
        _mailer = _from_env()
    return _mailer


def set_mailer(m: Mailer | None) -> None:
    """Override (tests). None resets to the environment-based default."""
    global _mailer
    _mailer = m
