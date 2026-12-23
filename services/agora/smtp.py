"""The one way Agora hands an e-mail to a mail relay: over TLS or not at all.

Three senders share it (each keeps its own message format and its own rules on when to retry):
notifications (security notices, digests, "something is waiting", staff alerts), support replies and the waitlist.
All read the same operator settings: AGORA_SMTP_HOST, _PORT (default 587), _USER, _PASSWORD, _FROM.

The port rule: port 465 = implicit TLS (the connection starts encrypted); every other port = STARTTLS, and a server
that does not offer it gets nothing. Certificate and host name are always verified. Keycloak and the chat engine follow
the same rule (infra/docker-compose.yml).

Failures say whether the relay may have the message:
- `NotSent`: certainly not accepted (connection, TLS, login, sender refused, a 4xx answer): try again later.
- `Refused`: permanently refused (5xx) for this recipient or message; nothing was delivered.
- `MaybeSent`: the connection failed while or after the content was transmitted: the relay may have accepted it.
Exception messages carry a stage and a code only, never an address or the relay's reply text.
"""
from __future__ import annotations

import contextlib
import os
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any

IMPLICIT_TLS_PORT = 465
DEFAULT_PORT = 587
HandOff = Callable[[], bool]


class MailNotConfigured(RuntimeError):
    """Production has no mail relay configured: nothing can be sent, and nothing may be counted as sent."""


class SendError(RuntimeError):
    def __init__(self, code: int | None = None, stage: str = "") -> None:
        self.code, self.stage = code, stage
        super().__init__(f"{stage or 'send'}: {code if code is not None else 'no reply'}")


class NotSent(SendError):
    """Certainly not accepted by the relay; safe to try again later."""


class NotSentToRecipient(NotSent):
    """The relay works and turned away this one recipient for now (4xx to RCPT: full mailbox, greylisting). Try this
    message again later; the others can go on."""


class Refused(SendError):
    """Permanently refused (5xx) for this recipient or message; nothing was delivered."""


class MaybeSent(SendError):
    """The connection failed while or after the content was transmitted; the relay may have accepted it."""


@dataclass(frozen=True)
class RelaySettings:
    host: str
    port: int
    user: str
    password: str
    sender: str  # empty = AGORA_SMTP_FROM is not set


def relay_settings() -> RelaySettings:
    """The operator's relay from the environment. `host` is empty when none is configured."""
    env = os.environ
    try:
        port = int(env.get("AGORA_SMTP_PORT", "").strip() or DEFAULT_PORT)
    except ValueError:
        port = DEFAULT_PORT
    return RelaySettings(env.get("AGORA_SMTP_HOST", "").strip(), port, env.get("AGORA_SMTP_USER", ""),
                         env.get("AGORA_SMTP_PASSWORD", ""), env.get("AGORA_SMTP_FROM", "").strip())


def _refusal(code: int, stage: str) -> SendError:
    return Refused(code, stage) if 500 <= code < 600 else NotSent(code, stage)


def close(conn: Any) -> None:
    try:
        conn.quit()
    except Exception:  # noqa: BLE001 - already gone
        with contextlib.suppress(Exception):
            conn.close()


class Relay:
    """One relay. A fresh connection per message: the volume is small and nothing is kept open between sends."""

    def __init__(self, host: str, port: int = DEFAULT_PORT, user: str = "", password: str = "", timeout: float = 15.0,
                 smtp_factory: Any = smtplib.SMTP, smtp_ssl_factory: Any = smtplib.SMTP_SSL) -> None:
        self.host, self.port, self.user, self.password, self.timeout = host, port, user, password, timeout
        self.smtp_factory, self.smtp_ssl_factory = smtp_factory, smtp_ssl_factory

    def connect(self) -> Any:
        """A TLS connection or an exception."""
        context = ssl.create_default_context()
        if self.port == IMPLICIT_TLS_PORT:
            conn = self.smtp_ssl_factory(self.host, self.port, timeout=self.timeout, context=context)
            try:
                conn.ehlo()
            except BaseException:
                close(conn)
                raise
            return conn
        conn = self.smtp_factory(self.host, self.port, timeout=self.timeout)
        try:
            conn.ehlo()
            conn.starttls(context=context)  # raises when the server does not offer it: never in clear text
            conn.ehlo()
        except BaseException:
            close(conn)
            raise
        return conn

    def send(self, msg: EmailMessage, to: str, hand_off: HandOff | None = None) -> None:
        """Send to one recipient, or raise one of the errors above. `hand_off` is called exactly once, after the
        recipient was accepted and right before the content; if it returns False nothing is sent (`NotSent`)."""
        data = msg.as_bytes(policy=policy.SMTP)
        try:
            conn = self.connect()
        except Exception as exc:  # noqa: BLE001 - refused, timeout, TLS, no STARTTLS: nothing was sent
            raise NotSent(stage=f"connect/{type(exc).__name__}") from None
        try:
            self._transmit(conn, parseaddr(str(msg["From"]))[1], to, data, hand_off)
        finally:
            close(conn)

    def _transmit(self, conn: Any, envelope_from: str, to: str, data: bytes, hand_off: HandOff | None) -> None:
        try:
            if self.user:
                conn.login(self.user, self.password)
            code, _ = conn.mail(envelope_from)
            if code != 250:
                raise NotSent(code, "sender")  # our configuration, not the recipient: try again later
            code, _ = conn.rcpt(to)
            if code not in (250, 251):
                raise NotSentToRecipient(code, "recipient") if 400 <= code < 500 and code != 421 \
                    else _refusal(code, "recipient")  # 421: the relay itself is closing
            if hand_off is not None and not hand_off():
                raise NotSent(stage="hand-off")
        except SendError:
            raise
        except Exception as exc:  # noqa: BLE001 - login, disconnects, timeouts, the hand-off's own failure
            raise NotSent(stage=f"before-data/{type(exc).__name__}") from None
        try:
            code, _ = conn.data(data)
        except smtplib.SMTPDataError as exc:  # the DATA command itself was refused: no content went out
            raise _refusal(exc.smtp_code, "data-command") from None
        except Exception as exc:  # noqa: BLE001 - the content may have been accepted
            raise MaybeSent(stage=f"data/{type(exc).__name__}") from None
        if code != 250:
            raise _refusal(code, "data")


def describe_failure(exc: BaseException) -> str:
    """What may be stored or shown to staff about a failed send: the class, the stage and the relay's code."""
    if isinstance(exc, MailNotConfigured):
        return "MailNotConfigured"
    return f"{type(exc).__name__} {exc}"[:200] if isinstance(exc, SendError) else type(exc).__name__[:200]
