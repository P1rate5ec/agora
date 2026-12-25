"""Deliveries to third-party bots: a durable outbox that turns into a log without message content.

`queue` writes a `bots_deliveries` row in the caller's transaction with the encrypted request body. After the commit
the side effect `bots.deliver` makes the first attempt; the job `bots.retry_deliveries` (every minute) makes the later
ones (`BACKOFF`) and picks up anything a crash left behind. An attempt claims its row with one conditional UPDATE, so
two workers never send the same attempt; a crash after the bot answered can repeat it, with the same
`X-Agora-Delivery` id (bots ignore an id they have seen, docs/bots.md). A bot that keeps failing is only tried by the
job, once per run, so it never slows down chat."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.config import get_settings
from agora.core.errors import NotFound
from agora.core.ids import new_id, utcnow
from agora.core.models import Group, User
from agora.core.notify import notify

from . import access, crypto, posting, webhook
from .models import Bot, BotCall, BotDelivery, BotDm

DELIVER = "bots.deliver"
BACKOFF = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15))  # then given up
MAX_AGE = timedelta(hours=1)
LEASE = timedelta(seconds=60)
FAILING_AFTER = 3  # failures in a row: no more attempts right after a chat message, only by the job
TELL_OWNER_AT = 5
KEEP_LOG = timedelta(days=14)
JOB_SECONDS = 40.0

TRIGGERS = {"command": "Command", "mention": "Mention", "all_messages": "Group message",
            "direct_message": "Direct message", "test": "Test"}
STATUSES = {"waiting": "Waiting", "delivered": "Delivered", "failed": "Not delivered",
            "expired": "Too old, not sent", "cancelled": "Cancelled"}
REPLIES = {"none": "No reply", "posted": "Reply posted", "not_posted": "Reply not posted",
           "received": "Reply received (test replies are not posted)"}
PROBLEMS = {
    "timeout": "Your server took longer than 5 seconds to answer.",
    "connect": "Agora could not connect to your server. Check that it is running and its certificate is valid.",
    "address": "The web address did not lead to a public server.",
    "redirect": "Your server answered with a redirect. Use the final address.",
    "http": "Your server answered with an error.",
    "reply_too_large": "Delivered, but the answer was too large to read.",
    "bad_reply": "Delivered, but the answer was not a JSON object like {\"reply\": \"text\"}.",
    "reply_refused": "Delivered, but the reply was not posted: the group does not let bots post, or the text is not allowed.",
    "secret": "The signing secret could not be read. Create a new one.",
    "not_allowed": "The bot was removed, paused or turned off before this was sent.",
}


def sender_ref(bot_id: str, user_id: str) -> str:
    """The sender id a bot sees: stable for that bot, different for every other bot, never the Agora id."""
    s = get_settings()
    key = hashlib.sha256(b"agora.bots.sender:" + (s.secrets_key or s.internal_webhook_secret).encode()).digest()
    return "usr_" + hmac.new(key, f"{bot_id}:{user_id}".encode(), hashlib.sha256).hexdigest()[:32]


def rate_ok(db: Session, bot_id: str, scope: str, limit: int, now: datetime) -> bool:
    """At most `limit` a minute per bot and scope; records the use when allowed. No text, only counts."""
    n = db.scalar(select(func.count()).select_from(BotCall).where(
        BotCall.bot_id == bot_id, BotCall.group_id == scope, BotCall.at > now - timedelta(minutes=1))) or 0
    if n >= limit:
        return False
    db.add(BotCall(bot_id=bot_id, group_id=scope, at=now))
    return True


def queue(db: Session, bot: Bot, trigger: str, body: dict[str, Any], *, sender: User | None = None,
          group: Group | None = None, dm: BotDm | None = None, source: str | None = None) -> BotDelivery | None:
    """Record one delivery. None when this chat message was already recorded for the bot, or nothing may be sent."""
    rid = new_id()
    data = {"version": 1, "delivery_id": rid, **body}
    row = BotDelivery(id=rid, bot_id=bot.id, source_key=(source or rid)[:100], trigger=trigger,
                      group_id=group.id if group else None, dm_id=dm.id if dm else None,
                      user_id=sender.id if sender else None, status="waiting", attempts=0,
                      payload_enc=crypto.encrypt(json.dumps(data, separators=(",", ":"), default=str)),
                      next_attempt_at=utcnow())
    if not access.may_receive(db, bot, row):
        return None
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        return None
    sideeffects.enqueue(db, DELIVER, {"delivery_id": rid}, key=f"{DELIVER}:{rid}")
    return row


def _save(db: Session) -> None:
    """Persist progress around the network call, inside the outbox or the job (elsewhere: flush)."""
    from agora.jobs import commit_point, job_context

    if job_context(db) is not None:
        commit_point(db)
    else:
        sideeffects.checkpoint(db)


def _claim(db: Session, row_id: str, now: datetime) -> BotDelivery | None:
    """Lease the row for one attempt (conditional UPDATE: exactly one worker gets it)."""
    res = db.execute(update(BotDelivery).where(BotDelivery.id == row_id, BotDelivery.status == "waiting",
                                               BotDelivery.next_attempt_at <= now)
                     .values(next_attempt_at=now + LEASE, attempts=BotDelivery.attempts + 1)
                     .execution_options(synchronize_session=False))
    if res.rowcount != 1:  # type: ignore[attr-defined]
        return None
    return db.get(BotDelivery, row_id, populate_existing=True)


def _finish(row: BotDelivery, status: str, problem: str = "", now: datetime | None = None) -> None:
    row.status, row.problem, row.finished_at, row.next_attempt_at = status, problem, now or utcnow(), None
    row.payload_enc = row.user_id = None


def signing_secrets(bot: Bot, now: datetime) -> list[str]:
    """The current secret, then the previous one while it is still valid after a rotation."""
    out = [crypto.decrypt(bot.webhook_secret_enc or "")]
    until = posting.aware(bot.webhook_secret_prev_until)
    if bot.webhook_secret_prev_enc and until and until > now:
        try:
            out.append(crypto.decrypt(bot.webhook_secret_prev_enc))
        except crypto.Unreadable:
            pass
    return out


def attempt(db: Session, row_id: str, now: datetime | None = None) -> str:
    """One attempt at one delivery. Returns the row's status afterwards, or "busy"."""
    now = now or utcnow()
    row = _claim(db, row_id, now)
    if row is None:
        return "busy"
    bot = db.get(Bot, row.bot_id, populate_existing=True)
    if bot is None or not access.may_receive(db, bot, row):
        _finish(row, "cancelled", "not_allowed", now)
        return row.status
    if now - (posting.aware(row.created_at) or now) > MAX_AGE or not row.payload_enc:
        _finish(row, "expired", "", now)
        return row.status
    try:
        body = crypto.decrypt(row.payload_enc).encode()
        secrets = signing_secrets(bot, now)
    except crypto.Unreadable:
        _finish(row, "failed", "secret", now)
        return row.status
    url, headers = bot.webhook_url or "", webhook.headers_for(secrets, row.id, row.attempts, body)
    _save(db)  # the attempt is recorded and no lock or transaction is held while the bot's server answers
    started = time.monotonic()
    res = webhook.get_webhook_client().send(url, body, headers)
    ms = int((time.monotonic() - started) * 1000)
    row = db.get(BotDelivery, row_id, populate_existing=True)
    bot = db.get(Bot, bot.id, populate_existing=True)
    if row is None or bot is None or row.status != "waiting":
        return "cancelled"  # the bot was removed meanwhile: whatever it answered is not used
    _record(db, bot, row, res, ms, now)
    db.flush()
    return row.status


def _record(db: Session, bot: Bot, row: BotDelivery, res: webhook.Result, ms: int, now: datetime) -> None:
    row.http_status, row.duration_ms = res.http_status, ms
    if res.ok:
        bot.failure_streak = 0
        problem = res.problem
        text = (res.reply or {}).get("reply")
        if isinstance(text, str) and text.strip():
            if row.trigger == "test":
                row.reply = "received"
            elif _post_reply(db, bot, row, text):
                row.reply = "posted"
            else:
                row.reply, problem = "not_posted", "reply_refused"
        _finish(row, "delivered", problem, now)
        return
    bot.failure_streak = (bot.failure_streak or 0) + 1
    again = res.retry and row.attempts <= len(BACKOFF)
    _tell_sender(db, bot, row, again)
    if bot.failure_streak == TELL_OWNER_AT and bot.owner_user_id:
        notify(db, bot.owner_user_id, "bots.failing", f"{bot.name} is not answering",
               "Agora could not reach your bot several times in a row. Its delivery list shows why.", {"bot_id": bot.id})
    if again:
        row.problem, row.next_attempt_at = res.problem, now + BACKOFF[row.attempts - 1]
    else:
        _finish(row, "failed", res.problem, now)


def _post_reply(db: Session, bot: Bot, row: BotDelivery, text: str) -> bool:
    if not access.may_receive(db, bot, row):
        return False
    if row.trigger == "direct_message":
        return posting.queue_dm(db, bot, row.user_id or "", text)
    return posting.queue_group_post(db, bot, row.group_id or "", _topic(row), text)


def _topic(row: BotDelivery) -> str:
    try:
        return (json.loads(crypto.decrypt(row.payload_enc or "")).get("message") or {}).get("topic") or "general"
    except (crypto.Unreadable, ValueError):
        return "general"


def _tell_sender(db: Session, bot: Bot, row: BotDelivery, again: bool) -> None:
    """Someone who spoke to the bot learns that it did not answer, instead of waiting in silence. Once per message;
    in a group only at the first failure in a row."""
    if row.noticed or row.trigger not in ("direct_message", "command", "mention"):
        return
    row.noticed = True
    text = f"{bot.name} did not answer." + (" Agora will try again for a short while." if again else "")
    if row.trigger == "direct_message":
        posting.queue_dm(db, bot, row.user_id or "", text, note=True)
    elif bot.failure_streak == 1:
        posting.queue_group_post(db, bot, row.group_id or "", _topic(row), text, note=True)


@sideeffects.handler(DELIVER, isolated=True)
def _first_attempt(db: Session, payload: dict[str, Any]) -> None:
    """Never raises for a bot's failure: later attempts belong to the job."""
    row = db.get(BotDelivery, payload.get("delivery_id"))
    bot = db.get(Bot, row.bot_id) if row is not None else None
    if row is None or bot is None or (bot.failure_streak >= FAILING_AFTER and row.trigger != "test"):
        return
    attempt(db, row.id)


def retry_due(db: Session, now: datetime | None = None, limit: int = 200) -> dict[str, int]:
    """Job (every minute): attempts that are due. A bot that fails is not tried again in the same run."""
    now = now or utcnow()
    out: dict[str, int] = {}
    skip: set[str] = set()
    started = time.monotonic()
    due = db.execute(select(BotDelivery.id, BotDelivery.bot_id).where(
        BotDelivery.status == "waiting", BotDelivery.next_attempt_at <= now)
        .order_by(BotDelivery.next_attempt_at, BotDelivery.created_at).limit(limit)).all()
    for row_id, bot_id in due:
        if bot_id in skip or time.monotonic() - started > JOB_SECONDS:
            continue
        res = attempt(db, row_id, now)
        _save(db)
        out[res] = out.get(res, 0) + 1
        if res in ("waiting", "failed"):
            skip.add(bot_id)
    return out


def purge(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: finished log lines after KEEP_LOG, rate-limit counters after an hour, and the content of deliveries that
    are past MAX_AGE (also when the module was off for a while)."""
    now = now or utcnow()
    old = db.execute(update(BotDelivery).where(BotDelivery.status == "waiting", BotDelivery.created_at < now - MAX_AGE)
                     .values(status="expired", problem="", payload_enc=None, user_id=None, next_attempt_at=None,
                             finished_at=now).execution_options(synchronize_session=False)).rowcount or 0
    gone = db.execute(delete(BotDelivery).where(BotDelivery.status != "waiting", BotDelivery.created_at < now - KEEP_LOG)
                      .execution_options(synchronize_session=False)).rowcount or 0
    calls = db.execute(delete(BotCall).where(BotCall.at < now - timedelta(hours=1))
                       .execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    return {"expired": int(old), "deleted": int(gone), "counters": int(calls)}


def cancel(db: Session, *, bot_id: str | None = None, group_id: str | None = None, user_id: str | None = None,
           trigger: str | None = None) -> int:
    """Waiting deliveries that match all given ids are cancelled and their content erased at once."""
    q = update(BotDelivery).where(BotDelivery.status == "waiting")
    for col, v in ((BotDelivery.bot_id, bot_id), (BotDelivery.group_id, group_id), (BotDelivery.user_id, user_id),
                   (BotDelivery.trigger, trigger)):
        if v is not None:
            q = q.where(col == v)
    db.flush()
    res = db.execute(q.values(status="cancelled", problem="not_allowed", payload_enc=None, user_id=None,
                              next_attempt_at=None, finished_at=utcnow())
                     .execution_options(synchronize_session="fetch"))
    return int(res.rowcount or 0)  # type: ignore[attr-defined]


def _iso(dt: datetime | None) -> str | None:
    d = posting.aware(dt)
    return d.isoformat() if d else None


def view(row: BotDelivery) -> dict[str, Any]:
    return {"id": row.id, "trigger": row.trigger, "trigger_label": TRIGGERS.get(row.trigger, "Message"),
            "status": row.status, "status_label": STATUSES.get(row.status, "Unknown"), "attempts": row.attempts,
            "http_status": row.http_status, "problem": PROBLEMS.get(row.problem), "duration_ms": row.duration_ms,
            "reply": row.reply, "reply_label": REPLIES.get(row.reply, "No reply"), "created_at": _iso(row.created_at),
            "finished_at": _iso(row.finished_at),
            "next_attempt_at": _iso(row.next_attempt_at) if row.status == "waiting" else None}


def log_of(db: Session, bot: Bot, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.scalars(select(BotDelivery).where(BotDelivery.bot_id == bot.id)
                      .order_by(BotDelivery.created_at.desc()).limit(max(1, min(limit, 200)))).all()
    return [view(r) for r in rows]


def one(db: Session, bot: Bot, delivery_id: str) -> dict[str, Any]:
    row = db.get(BotDelivery, delivery_id)
    if row is None or row.bot_id != bot.id:
        raise NotFound("delivery not found")
    return view(row)


def health(db: Session, bot: Bot) -> dict[str, str]:
    if bot.failure_streak:
        return {"state": "failing", "text": "The last delivery failed." if bot.failure_streak == 1
                else f"The last {bot.failure_streak} deliveries failed."}
    used = db.scalar(select(BotDelivery.id).where(BotDelivery.bot_id == bot.id, BotDelivery.status == "delivered").limit(1))
    return {"state": "ok", "text": "Deliveries work."} if used else {"state": "unused", "text": "Nothing delivered yet."}
