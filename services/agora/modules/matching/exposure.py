"""Exposure cap for the network ranker: OFF unless `AGORA_MATCHING_EXPOSURE_CAP` is a number above 0 (network
mode only; suggested value 20, twice the list length).

Without a cap a few people sit in very many members' lists and some in nobody's (measured on the offline model,
docs/matching-redesign.md: the most-shown person was in 53 of about 270 lists while 6% were in none). Being shown
to everyone is not kind to that person either: they get more requests than they can answer.

Rule: a person who has already appeared in `cap` members' lists this ISO week waits behind everyone who has not.
They are never removed: when a list cannot be filled without them they still appear.

What is stored, and what is not (privacy):
- `matching_exposure`: per person and week, ONE number: how many lists they appeared in. Never who saw them.
- `matching_exposure_counted`: per viewer, the last week their list was counted, so a reload does not count again.
  It says the member opened suggestions that week (the server log says as much), never whom they were shown.
- No pair (viewer, person shown) is ever written. Rows older than `KEEP_WEEKS` are deleted by `purge`.

Measured 2026-12-13 (same model): cap 30 and cap 20 cost no accuracy (recall@10 +0.002 and -0.002, inside the
noise) and bring the most-shown person from 53 lists to 30 or 20; cap 15 costs accuracy (-0.028).
"""
from __future__ import annotations

import os
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from .models import Exposure, ExposureCounted

CAP_ENV = "AGORA_MATCHING_EXPOSURE_CAP"
KEEP_WEEKS = 8


def cap() -> int:
    """Lists per week after which a person waits behind the others; 0 = no cap (default)."""
    try:
        return max(int(os.environ.get(CAP_ENV, "0")), 0)
    except ValueError:
        return 0


def week_of(when=None) -> str:
    iso = (when or utcnow()).isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def over_cap(db: Session, user_ids: list[str]) -> set[str]:
    """The people among `user_ids` who reached the cap this week (empty when the cap is off)."""
    limit = cap()
    if limit <= 0 or not user_ids:
        return set()
    rows = db.execute(select(Exposure.user_id).where(
        Exposure.week == week_of(), Exposure.shown >= limit, Exposure.user_id.in_(user_ids))).scalars()
    return set(rows)


def _first_count_this_week(db: Session, viewer_id: str, week: str) -> bool:
    """Mark the viewer as counted for `week`; False when they already were (also when another request of theirs
    got there first)."""
    done = db.execute(update(ExposureCounted).where(ExposureCounted.user_id == viewer_id, ExposureCounted.week != week)
                      .values(week=week)).rowcount
    if done:
        return True
    if db.execute(select(ExposureCounted.id).where(ExposureCounted.user_id == viewer_id)).first() is not None:
        return False
    try:
        with db.begin_nested():
            db.add(ExposureCounted(user_id=viewer_id, week=week))
            db.flush()
    except IntegrityError:
        return False
    return True


def record(db: Session, viewer_id: str, shown_ids: list[str]) -> bool:
    """Count one list for each person shown, once per viewer and week. Returns whether it counted. Safe when two
    requests arrive together: counts are added in the database, and a lost race on a new row falls back to that."""
    if cap() <= 0 or not shown_ids:
        return False
    week = week_of()
    if not _first_count_this_week(db, viewer_id, week):
        return False
    for uid in dict.fromkeys(shown_ids):
        bump = update(Exposure).where(Exposure.user_id == uid, Exposure.week == week).values(shown=Exposure.shown + 1)
        if db.execute(bump).rowcount:
            continue
        try:
            with db.begin_nested():
                db.add(Exposure(user_id=uid, week=week, shown=1))
                db.flush()
        except IntegrityError:
            db.execute(bump)
    db.flush()
    return True


def purge(db: Session) -> dict:
    """Job: delete counts older than KEEP_WEEKS (they are only ever read for the current week)."""
    oldest = week_of(utcnow() - timedelta(weeks=KEEP_WEEKS))
    n = db.execute(delete(Exposure).where(Exposure.week < oldest)).rowcount
    db.execute(delete(ExposureCounted).where(ExposureCounted.week < oldest))
    db.flush()
    return {"deleted": int(n or 0)}


def delete_for(db: Session, user_id: str) -> None:
    db.execute(delete(Exposure).where(Exposure.user_id == user_id))
    db.execute(delete(ExposureCounted).where(ExposureCounted.user_id == user_id))
