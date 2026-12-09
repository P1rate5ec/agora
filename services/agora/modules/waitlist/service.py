"""Waitlist: join (double opt-in), confirm, unsubscribe, the confirmation job, expiry, and staff views.

Privacy and CASL rules this file keeps (README.md has the why):
- `join` answers the same whatever the address's state (no enumeration) and never sends mail itself; the job
  `send_due_confirmations` sends the single confirmation, so a request for a new address costs the same time as one
  for a known address. A repeated join while an address is pending or confirmed changes nothing and sends nothing.
- At most one confirmation per sign-up: the row is claimed (confirmation_sent_at set and committed) BEFORE the send;
  a failed send deletes the row (the person may simply join again) instead of retrying.
- Tokens: the confirm token is random and only its SHA-256 is stored; the unsubscribe token is an HMAC of the row id
  (nothing stored), so every e-mail can carry a working link for as long as the row exists.
- Unsubscribe deletes the row at once and keeps only an anonymous count. Addresses never go to logs.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.config import get_settings
from agora.core.ids import utcnow

from . import mailer, wording
from .addresses import normalise_email
from .config import WaitlistSettings, is_open, sender_contact, waitlist_settings, web_url
from .models import WaitlistCounter, WaitlistEntry

log = logging.getLogger("agora.waitlist")
CLOSED_DETAIL = "The waitlist is not open yet."
JOINED = {"status": "check_inbox"}
_PURPOSE = b"agora.waitlist.unsubscribe:"
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]")


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite returns naive datetimes


def _lang(lang: str | None) -> str:
    return lang if lang in wording.LANGS else "en"


def sender_identity(s: WaitlistSettings, lang: str = "en") -> str:
    """Legal name and postal address as shown with the consent box and in e-mails."""
    name, address = s.sender_name.strip(), s.sender_address.strip()
    if not name and not address:
        return wording.UNSET_SENDER[_lang(lang)]
    return ", ".join(x for x in (name, address) if x)


def status() -> dict[str, Any]:
    """What the public page needs: open or not, the exact consent wording, the sender and the fields."""
    s = waitlist_settings()
    open_ = is_open(s)
    return {
        "open": open_,
        "consent": {"version": wording.CURRENT_CONSENT,
                    "text": {lang: wording.consent_text(wording.CURRENT_CONSENT, lang, sender_identity(s, lang))
                             for lang in wording.LANGS}},
        "sender": {"name": s.sender_name.strip(), "address": s.sender_address.strip(), "contact": sender_contact(s)},
        "fields": [{"key": k, "label": v} for k, v in wording.FIELDS.items()],
        "field_other_max": wording.FIELD_OTHER_MAX,
        "pending_days": max(1, s.pending_days),
    }


def clean_other(text: str | None) -> str | None:
    if not text:
        return None
    t = " ".join(_CONTROL.sub(" ", text).split())[: wording.FIELD_OTHER_MAX]
    return t or None


def _bump(db: Session, name: str, n: int = 1) -> None:
    if n <= 0:
        return
    if db.scalar(select(WaitlistCounter.id).where(WaitlistCounter.name == name)) is None:
        try:
            with db.begin_nested():
                db.add(WaitlistCounter(name=name, value=0))
                db.flush()
        except IntegrityError:
            pass  # created concurrently
    db.execute(update(WaitlistCounter).where(WaitlistCounter.name == name)
               .values(value=WaitlistCounter.value + n).execution_options(synchronize_session=False))
    db.flush()


def _expired(e: WaitlistEntry, now: datetime) -> bool:
    return e.status == "pending" and (aware(e.expires_at) or now) <= now


def join(db: Session, email: str, field: str, field_other: str | None, consent: bool, consent_version: str,
         lang: str = "en", now: datetime | None = None) -> dict[str, str]:
    """Record a sign-up request. The answer is identical for a new, pending or confirmed address."""
    s = waitlist_settings()
    if not is_open(s):
        raise HTTPException(status_code=403, detail=CLOSED_DETAIL)
    if consent is not True:
        raise HTTPException(status_code=422, detail="Tick the box to agree to receive these e-mails.")
    if consent_version != wording.CURRENT_CONSENT:
        raise HTTPException(status_code=409, detail="The wording of the consent changed. Reload the page and try again.")
    if field not in wording.FIELDS:
        raise HTTPException(status_code=422, detail="Choose a field of research.")
    address = normalise_email(email)  # router turns InvalidEmail into 422
    now, lang = now or utcnow(), _lang(lang)
    existing = db.scalar(select(WaitlistEntry).where(WaitlistEntry.email == address))
    if existing is not None and _expired(existing, now):
        db.delete(existing)
        db.flush()
        _bump(db, "expired")
        existing = None
    if existing is not None:
        return dict(JOINED)  # pending or confirmed: nothing changes, nothing is sent
    entry = WaitlistEntry(email=address, field=field, field_other=clean_other(field_other) if field == "other" else None,
                          status="pending", lang=lang, consent_version=wording.CURRENT_CONSENT,
                          consent_sender=sender_identity(s, lang)[:500], consented_at=now,
                          expires_at=now + timedelta(days=max(1, s.pending_days)))
    try:
        with db.begin_nested():
            db.add(entry)
            db.flush()
    except IntegrityError:
        pass  # the same address joined concurrently: same answer
    return dict(JOINED)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def confirm(db: Session, token: str, now: datetime | None = None) -> dict[str, str]:
    now = now or utcnow()
    entry = db.scalar(select(WaitlistEntry).where(WaitlistEntry.confirm_token_hash == _hash(token))) if token else None
    if entry is None or _expired(entry, now):
        raise HTTPException(status_code=400, detail="This confirmation link is not valid or has expired. You can join "
                                                    "the waitlist again.")
    if entry.status != "confirmed":
        entry.status, entry.confirmed_at = "confirmed", now
        db.flush()
    return {"status": "confirmed"}


# ---- unsubscribe tokens -----------------------------------------------------------------------------------------

def _unsub_key() -> bytes:
    s = get_settings()
    return (s.secrets_key or s.internal_webhook_secret).encode()


def _sig(entry_id: str) -> str:
    mac = hmac.new(_unsub_key(), _PURPOSE + entry_id.encode(), hashlib.sha256).digest()[:24]
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def unsubscribe_token(entry_id: str) -> str:
    """No expiry: CASL wants the link to work for at least 60 days after sending; it works while the row exists."""
    return f"{entry_id}.{_sig(entry_id)}"


def entry_id_from_token(token: str) -> str | None:
    entry_id, _, sig = (token or "").partition(".")
    if not entry_id or not sig or len(entry_id) > 64:
        return None
    return entry_id if hmac.compare_digest(sig, _sig(entry_id)) else None


def unsubscribe(db: Session, token: str) -> dict[str, str]:
    """Delete the address at once. A valid link for an address already gone gets the same answer."""
    entry_id = entry_id_from_token(token)
    if entry_id is None:
        raise HTTPException(status_code=400, detail="This unsubscribe link is not valid. Copy the whole link from the "
                                                    "e-mail, or contact us.")
    n = db.execute(delete(WaitlistEntry).where(WaitlistEntry.id == entry_id)
                   .execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    _bump(db, "unsubscribed", n)
    return {"status": "removed"}


def confirm_url(token: str) -> str:
    return f"{web_url()}/waitlist/confirm#token={token}"


def unsubscribe_page_url(entry_id: str) -> str:
    return f"{web_url()}/waitlist/unsubscribe#token={unsubscribe_token(entry_id)}"


def one_click_url(entry_id: str) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/v1/waitlist/unsubscribe/one-click?token={unsubscribe_token(entry_id)}"


def _mail(entry: WaitlistEntry, token: str, s: WaitlistSettings) -> mailer.Mail:
    lang = _lang(entry.lang)
    text = wording.BODY[lang].format(
        days=max(1, s.pending_days), confirm_url=confirm_url(token), unsubscribe_url=unsubscribe_page_url(entry.id),
        consent=wording.consent_text(entry.consent_version, lang, entry.consent_sender),
        sender_name=s.sender_name.strip() or wording.UNSET_SENDER[lang], sender_address=s.sender_address.strip() or "-",
        contact=sender_contact(s))
    headers = {"List-Unsubscribe": f"<{one_click_url(entry.id)}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    return mailer.Mail(entry.email, wording.SUBJECT[lang], text, headers)
