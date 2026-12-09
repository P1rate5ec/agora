"""Waitlist settings, read from AGORA_WAITLIST_* environment variables (module-local, like other module tunables;
core Settings is left alone). Defaults: the waitlist is CLOSED and e-mail goes to the in-memory fake.

In production the waitlist only opens when the CASL sender identity (legal name, postal address, contact) and a
real e-mail sender are configured: `problems()` lists what is missing, and the service then answers "not open yet"
exactly as if AGORA_WAITLIST_OPEN were off. Those values are blanks only the owner can fill (docs/NEEDS_HUMAN.md).
"""
from __future__ import annotations

import os

from pydantic_settings import BaseSettings, SettingsConfigDict

from agora.core.config import get_settings


class WaitlistSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGORA_WAITLIST_", extra="ignore")

    open: bool = False  # AGORA_WAITLIST_OPEN=true accepts new sign-ups (confirm and unsubscribe always work)
    # CASL sender identity, shown next to the consent box and in every e-mail. Owner-only blanks.
    sender_name: str = ""  # legal name of the person or company sending (AGORA_WAITLIST_SENDER_NAME)
    sender_address: str = ""  # postal (mailing) address (AGORA_WAITLIST_SENDER_ADDRESS)
    sender_contact: str = ""  # e-mail address or web page for questions; empty = the web app's /contact page
    email: str = "fake"  # fake | smtp (smtp also needs AGORA_SMTP_HOST, shared with the notifications e-mail)
    pending_days: int = 14  # an unconfirmed address and its link are deleted after this many days
    join_per_minute: int = 5  # joins per minute per network prefix (shared limiter; 0 disables)
    join_per_minute_per_address: int = 2  # joins per minute for one address (0 disables)


def waitlist_settings() -> WaitlistSettings:
    return WaitlistSettings()


def web_url() -> str:
    from agora.core.meetings import web_url as core_web_url

    return core_web_url()


def sender_contact(s: WaitlistSettings) -> str:
    return s.sender_contact.strip() or f"{web_url()}/contact"


def real_email(s: WaitlistSettings) -> bool:
    return s.email.strip().lower() == "smtp" and bool(os.environ.get("AGORA_SMTP_HOST", "").strip())


def problems(s: WaitlistSettings | None = None) -> list[str]:
    """Why the waitlist may not open in production (setting names only; never values). Empty outside production."""
    s = s or waitlist_settings()
    if not get_settings().is_production:
        return []
    out: list[str] = []
    if not s.sender_name.strip():
        out.append("AGORA_WAITLIST_SENDER_NAME (legal sender name) is not set")
    if not s.sender_address.strip():
        out.append("AGORA_WAITLIST_SENDER_ADDRESS (postal address) is not set")
    if not real_email(s):
        out.append("AGORA_WAITLIST_EMAIL=smtp with AGORA_SMTP_HOST is not set (confirmations would not be sent)")
    url = web_url()
    if not url.startswith("https://") or "localhost" in url or "127.0.0.1" in url:
        out.append("AGORA_WEB_URL must be the public https address of the web app (links in e-mails)")
    return out


def is_open(s: WaitlistSettings | None = None) -> bool:
    s = s or waitlist_settings()
    return bool(s.open) and not problems(s)
