"""Account deletion and retention for everything this module stores.

A notification is stored in the RECIPIENT's list, so deleting an account must also reach other people's rows: "New
message from <name>", "<name> would like to connect". They keep the item (their list does not jump) with the same neutral
wording `actors.view` already shows for someone they may not see, and without the name or the id.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import String, cast, delete, or_, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User

from .models import EmailNotice, EmailOutbox, NotificationItem, PushOutbox

FORMER = "a former member"
OUTBOX_DAYS = 30  # sent, failed, skipped and dropped pushes and e-mails: kept this long to look into delivery problems
OPEN = ("pending", "sending")
_FAST: dict[str, Any] = {"synchronize_session": False}


def _full_name(db: Session, user_id: str) -> str | None:
    """The name to look for in stored text. Only a name of two words or more: a single word ("Mark", "Will") would
    also match ordinary text. Rows that carry the member's id are found by the id whatever the name is."""
    user = db.get(User, user_id)
    name = " ".join((user.display_name or "").split()) if user is not None else ""
    return name if " " in name and len(name) >= 5 and name != "Deleted user" else None


def _strip(value: Any, user_id: str) -> Any:
    """`value` without anything that holds the id (a key, an entry, or a link that contains it)."""
    if isinstance(value, dict):
        return {k: _strip(v, user_id) for k, v in value.items()
                if user_id not in str(k) and not (isinstance(v, str) and user_id in v)}
    if isinstance(value, list):
        return [_strip(v, user_id) for v in value if not (isinstance(v, str) and user_id in v)]
    return value


def forget_person(db: Session, user_id: str) -> int:
    """Take a deleted member out of other people's notifications and queued mail."""
    from .pushprivacy import generic_title

    name = _full_name(db, user_id)
    match = [cast(NotificationItem.data, String).contains(user_id, autoescape=True)]
    if name:
        match += [NotificationItem.title.contains(name, autoescape=True), NotificationItem.body.contains(name, autoescape=True)]
    n = 0
    for item in db.scalars(select(NotificationItem).where(NotificationItem.user_id != user_id, or_(*match))
                           .execution_options(yield_per=500)):
        item.title, item.body, item.data = generic_title(item.kind), "", _strip(item.data or {}, user_id)
        n += 1
    push = cast(PushOutbox.message, String)
    db.execute(delete(PushOutbox).where(or_(push.contains(user_id, autoescape=True),
                                            *([push.contains(name, autoescape=True)] if name else [])))
               .execution_options(**_FAST))
    db.execute(delete(EmailNotice).where(EmailNotice.actor_id == user_id).execution_options(**_FAST))
    if name:
        about = or_(EmailOutbox.text.contains(name, autoescape=True), EmailOutbox.subject.contains(name, autoescape=True))
        db.execute(delete(EmailOutbox).where(about, EmailOutbox.status.not_in(OPEN)).execution_options(**_FAST))
        for mail in db.scalars(select(EmailOutbox).where(about)):
            mail.subject, mail.text = mail.subject.replace(name, FORMER), mail.text.replace(name, FORMER)
    db.flush()
    return n


def prune_outboxes(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Retention: pushes and e-mails that are finished (whatever the outcome) go after OUTBOX_DAYS, and the text of one
    that was sent is not kept at all: it has left, and the member has it."""
    now = now or utcnow()
    out: dict[str, int] = {}
    for key, model in (("push", PushOutbox), ("email", EmailOutbox)):
        res = db.execute(delete(model).where(model.status.not_in(OPEN), model.updated_at < now - timedelta(days=OUTBOX_DAYS))
                         .execution_options(**_FAST))
        out[key] = int(res.rowcount or 0)  # type: ignore[attr-defined]
    db.execute(update(EmailOutbox).where(EmailOutbox.status == "sent", EmailOutbox.text != "",
                                         EmailOutbox.updated_at < now - timedelta(days=1))
               .values(text="", updated_at=EmailOutbox.updated_at).execution_options(**_FAST))
    db.flush()
    return out
