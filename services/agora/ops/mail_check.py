"""Does e-mail leave this server? Sends one test message through each of Agora's senders and reports each result:

    python -m agora.ops.mail_check --to you@your-domain.example

Run it inside the api container (and the worker container, which sends most mail), so it uses the settings the service
uses. Senders: notifications (security notices, notices, digests, staff alerts), support replies, waitlist. "sent" means
the mail server accepted the message over TLS: check the mailbox, and the spam folder, to know that it arrived.
Exit status: 0 when at least one was sent and none failed, 1 otherwise. No address or password is printed."""
from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from email.utils import parseaddr

from agora.core.ids import new_id
from agora.smtp import IMPLICIT_TLS_PORT, MailNotConfigured, describe_failure, relay_settings

SUBJECT = "Agora mail check"
Outcome = tuple[str, str]  # (sent | skipped | failed, detail)


def _text(name: str) -> str:
    return f"This is a test from Agora's {name} sender (python -m agora.ops.mail_check).\nIf you can read this, it works.\n"


def _notifications(to: str) -> Outcome:
    from agora.modules.notifications import emailer

    sender = emailer.get_email_sender()
    if sender.name != "smtp":
        return "skipped", "AGORA_SMTP_HOST is not set: a stand-in records messages, nothing leaves"
    sender.send(emailer.Email(to, f"{SUBJECT}: notifications", _text("notifications"), idempotency_key=new_id()))
    return "sent", ""


def _support(to: str) -> Outcome:
    from agora.modules.support import mailer

    sender = mailer.get_mailer()
    if not isinstance(sender, mailer.SmtpMailer):
        return "skipped", "AGORA_SMTP_HOST is not set: a stand-in records messages, nothing leaves"
    sender.send(to, f"{SUBJECT}: support", _text("support"), key=new_id())
    return "sent", ""


def _waitlist(to: str) -> Outcome:
    from agora.modules.waitlist import mailer

    sender = mailer.get_sender()
    if sender.name != "smtp":
        return "skipped", "AGORA_WAITLIST_EMAIL=smtp is not set: the waitlist sends no e-mail"
    sender.send(mailer.Mail(to, f"{SUBJECT}: waitlist", _text("waitlist")))
    return "sent", ""


SENDERS: dict[str, Callable[[str], Outcome]] = {"notifications": _notifications, "support": _support, "waitlist": _waitlist}


def check(to: str) -> dict[str, Outcome]:
    out: dict[str, Outcome] = {}
    for name, send in SENDERS.items():
        try:
            out[name] = send(to)
        except MailNotConfigured as exc:
            out[name] = ("failed", str(exc))
        except Exception as exc:  # noqa: BLE001 - reported, and the next sender is still tried
            out[name] = ("failed", describe_failure(exc))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agora.ops.mail_check",
                                     description="Send a test message from each Agora sender and report each result")
    parser.add_argument("--to", required=True, help="the address that gets the test messages")
    to = parser.parse_args(argv).to.strip()
    if parseaddr(to)[1] != to or to.count("@") != 1:
        parser.error("--to must be one plain e-mail address")
    relay = relay_settings()
    if relay.host:
        tls = "implicit TLS" if relay.port == IMPLICIT_TLS_PORT else "STARTTLS"
        sys.stdout.write(f"mail server: {relay.host} port {relay.port} ({tls}), login {'yes' if relay.user else 'no'}, "
                         f"sender {'set' if relay.sender else 'NOT SET (AGORA_SMTP_FROM)'}\n")
    else:
        sys.stdout.write("mail server: none (AGORA_SMTP_HOST is not set)\n")
    results = check(to)
    for name, (state, detail) in results.items():
        sys.stdout.write(f"{name:14} {state}{': ' + detail if detail else ''}\n")
    states = [s for s, _ in results.values()]
    return 0 if "sent" in states and "failed" not in states else 1


if __name__ == "__main__":
    raise SystemExit(main())
