"""E-mail: security notices (sent at once) and the outbox that sends them, the digests (digest.py) and the immediate
notices (written in notices.py), with a signed one-click unsubscribe link (CASL). Addresses that bounced or complained
get nothing more (suppression.py).

Plain text; the HTML version is made from it when it is sent (agora/mailhtml.py). Bodies of notifications (which can be private message text) are left out unless the
member opted in with `email_include_body`; security notices carry their own text (it is about the account).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.config import get_settings
from agora.core.crypto import same_secret
from agora.core.ids import utcnow
from agora.core.meetings import web_url
from agora.core.models import User
from agora.smtp import MailNotConfigured, NotSent, describe_failure, no_such_mailbox, sender_identity

from . import claim, emailer, kinds, notices, suppression
from .models import EmailOutbox, MailSuppression, NotificationPreference

log = logging.getLogger("agora.notifications.mail")
MAX_ATTEMPTS = 6
# While our own relay is missing or not taking mail, a message is kept and tried hourly this long before it is given up.
OUTAGE_RETRY = timedelta(days=3)
SECURITY_PREFIX = "security."
_PURPOSE = b"agora.notifications.unsubscribe:"


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite returns naive datetimes


def is_security(kind: str) -> bool:
    return kind.startswith(SECURITY_PREFIX)


# ---- unsubscribe tokens ----------------------------------------------------------------------

def _key() -> bytes:
    s = get_settings()
    return (s.secrets_key or s.internal_webhook_secret).encode()


def _sig(user_id: str) -> str:
    mac = hmac.new(_key(), _PURPOSE + user_id.encode(), hashlib.sha256).digest()[:18]
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def unsubscribe_token(user_id: str) -> str:
    """No expiry on purpose: CASL wants the link to keep working for at least 60 days after sending."""
    uid = base64.urlsafe_b64encode(user_id.encode()).rstrip(b"=").decode()
    return f"{uid}.{_sig(user_id)}"


def user_from_token(token: str) -> str | None:
    try:
        uid_part, sig = token.split(".", 1)
        user_id = base64.urlsafe_b64decode(uid_part + "=" * (-len(uid_part) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        return None
    return user_id if user_id and same_secret(sig, _sig(user_id)) else None


def unsubscribe_url(user_id: str) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/v1/notifications/unsubscribe?token={unsubscribe_token(user_id)}"


_FOOTER = {
    "en": ("Agora: the free market of ideas", "Choose what Agora e-mails you: {url}",
           "Unsubscribe from notices and digests: {url}",
           "Security notices about your own account are always sent, even after you unsubscribe."),
    "fr": ("Agora : le libre marché des idées", "Choisir ce qu’Agora vous envoie par courriel : {url}",
           "Se désabonner des avis et des résumés : {url}",
           "Les avis de sécurité sur votre compte sont toujours envoyés, même après un désabonnement."),
}


def footer(user_id: str, security: bool = False, lang: str = "en") -> str:
    """Who sends it (with a postal address once the operator set one), how to change it, how to stop it (CASL)."""
    about, choose, stop, always = _FOOTER.get(lang, _FOOTER["en"])
    lines = ["", "-- ", about, sender_identity(), choose.format(url=f"{web_url()}/settings/notifications"),
             stop.format(url=unsubscribe_url(user_id)), always if security else ""]
    return "\n".join(x for i, x in enumerate(lines) if x or i == 0) + "\n"


# ---- queue and send --------------------------------------------------------------------------

def queue(db: Session, user_id: str, kind: str, subject: str, text: str, now: datetime | None = None) -> EmailOutbox:
    row = EmailOutbox(user_id=user_id, kind=kind[:64], subject=subject[:300], text=text,
                      next_attempt_at=now or utcnow())
    db.add(row)
    db.flush()
    return row


# Something the member may not have done themselves: the mail says what to do then.
_NOT_BY_THEM = ("security.account_frozen", "security.account_unfrozen", "security.vault_recovery_approved",
                "security.vault_recovery_declined", "security.vault_recovery_contact_left",
                "security.vault_recovery_contact_key_changed")
SECURITY_PER_HOUR = 8  # after that one mail says there is more, in the app; a loop somewhere is not hundreds of mails
MORE_SECURITY = "security.more"


def _too_many(db: Session, user_id: str, now: datetime) -> str | None:
    """None: send it. "say": this many already, tell them once. "quiet": told already."""
    kinds_sent = db.scalars(select(EmailOutbox.kind).where(
        EmailOutbox.user_id == user_id, EmailOutbox.kind.startswith(SECURITY_PREFIX, autoescape=True),
        EmailOutbox.created_at > now - timedelta(hours=1)).limit(SECURITY_PER_HOUR + 1)).all()
    if MORE_SECURITY in kinds_sent:
        return "quiet"
    return "say" if len(kinds_sent) >= SECURITY_PER_HOUR else None


def queue_security(db: Session, user_id: str, kind: str, title: str, body: str, now: datetime,
                   data: dict | None = None) -> EmailOutbox | None:
    user = db.get(User, user_id)
    if user is None or not user.email or user.status == "deleted" or user.is_agent:
        return None
    page = kinds.link(kind, data) or "/settings/account#security"
    more = _too_many(db, user_id, now)
    if more == "quiet":
        return None
    if more == "say":
        kind, page = MORE_SECURITY, "/notifications"
        title = "There are more security notices in your account"
        body = "A lot happened in a short time. The rest is in Agora, not in your mailbox."
    text = f"Hello,\n\n{title}\n" + (f"\n{body}\n" if body else "") + f"\nOpen this in Agora: {web_url()}{page}\n"
    if kind not in _NOT_BY_THEM:
        text += "\nIf this was not you, open Agora, go to Settings > Account > Security and sign out everywhere, then " \
                "change how you sign in.\n"
    row = queue(db, user_id, kind, f"Agora security notice: {title}"[:300], text + footer(user_id, True), now)
    row.created_at = now
    send_row(db, row, now)  # at once; on failure the outbox job retries
    return row


def _headers(user_id: str) -> dict[str, str]:
    return {"List-Unsubscribe": f"<{unsubscribe_url(user_id)}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}


def _lang(db: Session, row: EmailOutbox) -> str:
    """The language the text is written in (security notices are English for now)."""
    if is_security(row.kind):
        return "en"
    return db.scalar(select(NotificationPreference.language).where(NotificationPreference.user_id == row.user_id)) or "en"


def send_row(db: Session, row: EmailOutbox, now: datetime | None = None, durable: bool = False) -> str:
    """Claim the row (claim.py: one sender per row), send it, record the outcome. Returns the row's status, or
    "claimed" when another sender holds it (or it is not due)."""
    now = now or utcnow()
    got = claim.claim(db, EmailOutbox, row.id, now)
    if got is None:
        db.refresh(row)
        return "claimed"
    token = got.claimed_by
    user = db.get(User, row.user_id)
    paused = not is_security(row.kind) and paused_recipient(db, row.user_id)
    if user is not None and not paused:
        from .sendcheck import drop_reason

        # Queued before its module was switched off or the recipient was banned, deactivated or deleted: dropped
        # for good (never sent, never retried). Security notices about the account itself are exempt.
        if reason := drop_reason(db, row.user_id, row.kind):
            claim.finish(db, EmailOutbox, row, token, status="dropped", last_error=reason)
            return row.status
    if user is None or not user.email or user.status == "deleted" or paused:
        claim.finish(db, EmailOutbox, row, token, status="skipped")
        return row.status
    if not suppression.may_mail(db, user.email, is_security(row.kind)):  # the mailbox is gone, or its owner said stop
        claim.finish(db, EmailOutbox, row, token, status="skipped", last_error="suppressed")
        return row.status
    if row.attempts > MAX_ATTEMPTS:  # claimed again after senders kept dying mid-send
        claim.finish(db, EmailOutbox, row, token, status="failed", last_error="sender lease expired")
        return row.status
    subject, text, notice_ids = row.subject, row.text, []
    if row.kind == notices.KIND:  # written now, from what still counts and what the member may see now
        plan = notices.plan(db, row.user_id, now)
        if plan.wait_until is not None:  # quiet hours or the throttle: not an attempt
            claim.finish(db, EmailOutbox, row, token, status="pending", next_attempt_at=plan.wait_until,
                         attempts=row.attempts - 1)
            claim.commit_point(db, durable)
            return row.status
        if not plan.ids:
            claim.finish(db, EmailOutbox, row, token, status="skipped")
            claim.commit_point(db, durable)
            return row.status
        subject, text, notice_ids = plan.subject, plan.text, plan.ids
    claim.commit_point(db, durable)  # the claim is durable before the provider call (inside the worker)
    try:
        emailer.get_email_sender().send(emailer.Email(user.email, subject, text, _headers(row.user_id),
                                                      idempotency_key=row.id, lang=_lang(db, row)))
        values: dict = {"status": "sent", "last_error": ""}
        notices.done(db, notice_ids, sent_to=row.user_id if notice_ids else None, now=now)
    except Exception as exc:  # noqa: BLE001 - recorded and retried
        values = _failed(row, exc, now)
        if no_such_mailbox(exc):
            suppression.record(db, user.email, suppression.BOUNCE, now)
        if values["status"] == "failed":
            notices.done(db, notice_ids)
    if not claim.finish(db, EmailOutbox, row, token, **values):
        log.warning("e-mail outbox row lost its claim before finishing; the new owner decides")
    claim.commit_point(db, durable)
    return row.status


def _failed(row: EmailOutbox, exc: Exception, now: datetime) -> dict:
    """The outcome of a failed send. A relay that is missing or not taking mail is our problem, not the message's: such
    a message is kept for OUTAGE_RETRY. Never counted as sent."""
    err = describe_failure(exc)
    log.warning("e-mail send failed (%s)", err)
    if no_such_mailbox(exc):  # trying again would only hurt how receivers see the rest of our mail
        return {"status": "failed", "last_error": err}
    outage = isinstance(exc, MailNotConfigured | NotSent) and (aware(row.created_at) or now) > now - OUTAGE_RETRY
    if row.attempts >= MAX_ATTEMPTS and not outage:
        return {"status": "failed", "last_error": err}
    wait = min(3600, 60 * 2 ** (row.attempts - 1))
    return {"status": "pending", "last_error": err, "next_attempt_at": now + timedelta(seconds=wait),
            "attempts": min(row.attempts, MAX_ATTEMPTS - 1) if outage else row.attempts}


def health(db: Session, now: datetime | None = None) -> dict:
    """For staff: is member e-mail leaving Agora? Counts, times and an error class only (no address, no text)."""
    now = now or utcnow()
    try:
        relay = "smtp" if emailer.get_email_sender().name == "smtp" else "fake"
    except MailNotConfigured:
        relay = "none"
    waiting = EmailOutbox.status.in_(("pending", "sending"))
    held = db.execute(select(func.count(), func.min(EmailOutbox.created_at)).where(
        waiting, EmailOutbox.last_error != "")).one()
    failed = db.scalar(select(func.count()).select_from(EmailOutbox).where(
        EmailOutbox.status == "failed", EmailOutbox.updated_at > now - timedelta(days=7))) or 0
    last = db.execute(select(EmailOutbox.last_error, EmailOutbox.updated_at).where(EmailOutbox.last_error != "",
                      EmailOutbox.status.not_in(("dropped", "skipped")))
                      .order_by(EmailOutbox.updated_at.desc()).limit(1)).first()
    oldest, last_at = aware(held[1]), aware(last[1]) if last else None
    return {"relay": relay, "ok": relay != "none" and not held[0] and not failed, "retrying": int(held[0]),
            "oldest_retrying_at": oldest.isoformat() if oldest else None, "failed_7d": int(failed),
            "sender_identity": bool(sender_identity()),
            "suppressed": int(db.scalar(select(func.count()).select_from(MailSuppression)) or 0),
            "last_error": last[0] if last else "", "last_error_at": last_at.isoformat() if last_at else None}


def process_email_outbox(db: Session, now: datetime | None = None, limit: int = 100,
                         durable: bool = False) -> dict[str, int]:
    now = now or utcnow()
    stats = {"sent": 0, "retry": 0, "failed": 0, "skipped": 0, "dropped": 0}
    clock = claim.pass_clock(now)
    for row_id in claim.due_ids(db, EmailOutbox, now, limit):
        row = db.get(EmailOutbox, row_id)
        if row is None:
            continue
        status = send_row(db, row, clock(), durable)  # each row's lease runs from its own claim time
        if status in ("claimed", "sending"):
            continue
        stats["retry" if status == "pending" else status] += 1
    return stats


# ---- who may get mail ------------------------------------------------------------------------

def paused_recipient(db: Session, user_id: str) -> bool:
    """An account that is paused or never finished the age check (status "pending", or the check not passed for
    the current minimum age; an AI agent goes with its owner). It gets only `security.*` notices about itself:
    nothing from other people or features is stored, pushed or e-mailed (moderation
    notices and support replies are stored in-app only: service.KEPT_WHILE_PAUSED)."""
    from agora.core.auth import age_passed

    user = db.get(User, user_id)
    if user is not None and user.is_agent and user.owner_user_id:
        user = db.get(User, user.owner_user_id)
    if user is None or user.is_agent:
        return False  # group and system agents (no owner): not a person's account
    return user.status == "pending" or not age_passed(user)


def reachable(db: Session, user_id: str) -> bool:
    """moderation.api.is_reachable (the one contact rule): no digest to a held or never-checked account."""
    try:
        from agora.modules.moderation import api as mod
    except ImportError:
        return True
    fn = getattr(mod, "is_reachable", None)
    return bool(fn(db, user_id)) if fn is not None else True


def send_digests(db: Session, now: datetime | None = None) -> dict[str, int]:
    from . import digest

    return digest.send_digests(db, now)
