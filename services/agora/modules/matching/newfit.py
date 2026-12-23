"""The notice "new people fit your work". OFF unless `AGORA_MATCHING_NEW_FIT=on`; then each member may turn it on
(it starts off for everyone).

Why: on a small, young server a member opens Discover, sees everyone there is, and never hears when somebody who fits
joins. Once a week at most, a member who asked for it is told how many new people fit; who they are is only in the
app, in Discover, after the usual rules.

Who counts
- NEW: their profile first had enough to match on (`Fingerprint.ready_at`, set once: joining, or completing a thin
  profile) after the member last looked. Opening the suggestions counts as looking. Nobody is new for longer than
  `NEW_FOR`.
- FIT: `service.ranked`, the list Discover itself would show this member now, from the same code: blocks, open requests,
  connections, skips, saved, goals, languages, younger members, paused or held accounts, hidden profiles and the
  co-author opt-out are Discover's own rules, not a copy of them.
- STRONG: a place, never a similarity number (numbers of different members or models cannot be compared): among the
  first `TOP_PLACES` of that list AND in the best `TOP_SHARE` of everybody the ranker could order for this member (on a
  server of thirty the first ten places are a third of all members, which says little). Someone with nothing at all in
  common with the member does not count, whatever their place.

Never about one person: `MIN_PEOPLE` strong new people are needed before anything is said. Fewer wait, unmentioned, and are
counted together with later ones; the wait itself says nothing. Two more things keep it from pointing at somebody:
- a member's look happens once a week on their own day, whatever came of the last one, so the hour of a notice is not
  the hour the last person joined;
- the notice carries a number and nothing else (no ids in its data), and Discover does not mark anyone as new.
Discover itself shows new people to whoever opens it, as it always did; this adds no way to learn more than that.

Stored: the member's choice and three times. Never who was found.

Respected: the notification settings for the kind, pause (the look waits until the pause is over, nothing is lost),
quiet hours (push and e-mail wait), one-click unsubscribe. Turning the notice off also stops one that is queued.

Cost: one query for the due members and one for the new people per run; a member with fewer than `MIN_PEOPLE` new people on
the whole server is done without ranking; the others cost one suggestions call without its cards. At most `BATCH` members and about
`RUN_SECONDS` per run, longest waiting first; whoever is left comes first in the next one (measured:
docs/matching-redesign.md, section 11)."""
from __future__ import annotations

import logging
import os
import time
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.errors import NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from .models import Fingerprint, NewFit

log = logging.getLogger("agora.matching")

NEW_FIT_ENV = "AGORA_MATCHING_NEW_FIT"
KIND = "matching.new_fit"
EVERY = timedelta(days=7)
NEW_FOR = timedelta(days=56)
MIN_PEOPLE = 3
TOP_PLACES = 10  # one Discover list
TOP_SHARE = 0.25
BATCH = 500
RUN_SECONDS = 60.0  # a run never keeps the worker from its other jobs for longer (plus one member)
CHUNK = 500  # ids per IN (...) list

TITLE = {"en": "{n} new people fit your work", "fr": "{n} nouvelles personnes correspondent à vos travaux"}
BODY = {"en": "They joined or completed their profile recently. Open Discover to see your suggestions.",
        "fr": "Elles se sont inscrites ou ont complété leur profil récemment. Ouvrez Découvrir pour voir vos suggestions."}


class NewFitIn(BaseModel):
    wanted: bool


def enabled() -> bool:
    return os.environ.get(NEW_FIT_ENV, "off").strip().lower() in {"on", "1", "true", "yes"}


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)  # SQLite returns naive datetimes


# ---- the member's choice ---------------------------------------------------------------------

def _row(db: Session, user_id: str) -> NewFit | None:
    return db.execute(select(NewFit).where(NewFit.user_id == user_id)).scalar_one_or_none()


def wanted(db: Session, user_id: str) -> bool:
    """Is the notice on for this member right now? (Also asked just before a queued push or e-mail leaves.)"""
    row = _row(db, user_id) if enabled() else None
    return row is not None and row.wanted


def view(db: Session, user_id: str) -> dict:
    return {"enabled": True, "wanted": wanted(db, user_id)} if enabled() else {"enabled": False}


def save(db: Session, user_id: str, want: bool, now: datetime | None = None) -> dict:
    if not enabled():
        raise NotFound("not available")
    now = now or utcnow()
    row = _row(db, user_id)
    if row is None:
        row = NewFit(user_id=user_id, wanted=False, since=now, looked_at=now)
        db.add(row)
    if want and not row.wanted:
        # From now on, and the first look a week from now: switching off and on never brings a notice sooner.
        row.since = row.looked_at = now
    row.wanted = want
    db.flush()
    return view(db, user_id)


def seen(db: Session, user_id: str, now: datetime | None = None) -> None:
    """The member opened their suggestions: whoever is there now is not news to them any more."""
    row = _row(db, user_id) if enabled() else None
    if row is not None and row.wanted:
        row.since = now or utcnow()
        db.flush()


def export_for(db: Session, user_id: str) -> dict | None:
    row = _row(db, user_id)
    return None if row is None else {
        "wanted": row.wanted, "new_since": row.since.isoformat(), "last_look": row.looked_at.isoformat(),
        "last_notice": row.notified_at.isoformat() if row.notified_at else None}


def delete_for(db: Session, user_id: str) -> None:
    db.execute(delete(NewFit).where(NewFit.user_id == user_id))


# ---- the weekly look -------------------------------------------------------------------------

def strong(db: Session, user_id: str) -> set[str]:
    """The people who fit this member strongly now: a place in the list, never a number (module docstring)."""
    from . import service

    got = service.ranked(db, user_id, limit=TOP_PLACES)
    places = min(TOP_PLACES, int(got.pool * TOP_SHARE))
    return set(got.order[:places]) & got.related


def _chunks(ids: Iterable[str]) -> Iterator[list[str]]:
    todo = list(ids)
    return (todo[i:i + CHUNK] for i in range(0, len(todo), CHUNK))


def _listening(db: Session, user_ids: list[str], now: datetime) -> set[str]:
    """Those who can be told now: a member in good standing who has not paused or switched off this kind."""
    from agora.modules.notifications import api as notifications

    from . import service

    out: set[str] = set()
    for ids in _chunks(user_ids):
        out |= notifications.listening(db, ids, KIND, now) & set(service._active_humans(db, ids))
    return out


def _new_people(db: Session, now: datetime) -> dict[str, datetime]:
    """Everybody on the server who can still be new to someone, and since when."""
    from . import service

    rows = db.execute(select(Fingerprint.user_id, Fingerprint.ready_at).where(
        Fingerprint.ready_at > now - NEW_FOR, Fingerprint.vector.is_not(None))).all()
    ready = {uid: _aware(at) for uid, at in rows if at is not None}
    live: set[str] = set()
    for ids in _chunks(ready):
        live |= set(service._active_humans(db, ids))
    return {uid: at for uid, at in ready.items() if uid in live}


def look(db: Session, user_id: str, people: dict[str, datetime], now: datetime) -> bool:
    """One member's weekly look. True when they were told something."""
    from agora.modules.notifications import api as notifications

    row = db.execute(select(NewFit).where(NewFit.user_id == user_id).with_for_update()
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if row is None or not row.wanted or _aware(row.looked_at) > now - EVERY:
        return False  # changed their mind, or another run was faster
    row.looked_at = now  # whatever comes of it (module docstring: never about one person)
    start = _aware(row.since)
    new = {uid for uid, at in people.items() if at > start and uid != user_id}
    if len(new) < MIN_PEOPLE:
        return False
    n = len(new & strong(db, user_id))
    if n < MIN_PEOPLE:
        return False  # they stay new, and are counted with later ones
    row.since = row.notified_at = now
    db.flush()
    lang = notifications.language_of(db, user_id) or "en"
    notify(db, user_id, KIND, TITLE[lang].format(n=n), BODY[lang], {"count": n})
    return True


def run(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job (hourly): the weekly look of every member whose week is over."""
    from agora.jobs import each_item

    if not enabled():
        return {"looked": 0, "told": 0}
    now = now or utcnow()
    due = list(db.execute(select(NewFit.user_id).where(NewFit.wanted.is_(True), NewFit.looked_at <= now - EVERY)
                          .order_by(NewFit.looked_at, NewFit.user_id)).scalars())
    if not due:
        return {"looked": 0, "told": 0}
    can_hear = _listening(db, due, now)
    todo = [uid for uid in due if uid in can_hear][:BATCH]
    people = _new_people(db, now) if todo else {}
    looked = told = 0
    stop = time.monotonic() + RUN_SECONDS
    for uid in todo:
        if time.monotonic() >= stop:
            break
        looked += 1
        with each_item(db, "matching.new_fit"):
            told += look(db, uid, people, now)
    return {"looked": looked, "told": told}
