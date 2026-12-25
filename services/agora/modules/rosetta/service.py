"""Blind Spot Report state: consent, the one-run-at-a-time claim, the daily limit, views and feedback."""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import pipeline, search
from .models import RosettaConsent, RosettaFeedback, RosettaReport

MAX_RUNS_PER_DAY = 3
AUTO_REFRESH_MIN_HOURS = 6
CLAIM_MINUTES = 5  # a run that never finished stops blocking after this

NOTICE = ("Suggested bridges, checked only against real papers returned by a literature search. "
          "They can still be wrong or trivial; tell us.")
OPT_IN_NOTICE = ("The Blind Spot Report reads your profile and research with AI. Turn on AI features in Settings to "
                 "generate it; nothing is sent to the AI model until you do.")
SEARCH_NOTICE = ("To find papers, short descriptions of your research problems are sent to OpenAlex, an outside "
                 "literature search service. They are written from your profile and research, never from fields you "
                 "marked private. If the AI cannot reword them, your own open questions or the start of your bio are "
                 "sent as written. Your name, account and e-mail are not sent.")
NOT_CONFIGURED = "The literature search is not set up on this server yet, so no report can be written."


def _aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def ai_opted_in(db: Session, user_id: str) -> bool:
    """The member turned on AI features (agents settings). Off, or the agents module missing: no generation."""
    try:
        from agora.modules.agents import api as agents_api

        return bool(agents_api.ai_opted_in(db, user_id))
    except Exception:  # noqa: BLE001
        return False


def search_consented(db: Session, user_id: str) -> bool:
    return db.scalar(select(RosettaConsent.id).where(RosettaConsent.user_id == user_id)) is not None


def set_search_consent(db: Session, user_id: str, agreed: bool) -> None:
    if not agreed:
        db.execute(delete(RosettaConsent).where(RosettaConsent.user_id == user_id))
    elif not search_consented(db, user_id):
        try:
            with db.begin_nested():
                db.add(RosettaConsent(user_id=user_id))
                db.flush()
        except IntegrityError:
            pass  # agreed at the same moment elsewhere
    db.flush()


def get_row(db: Session, user_id: str, lock: bool = False) -> RosettaReport | None:
    q = select(RosettaReport).where(RosettaReport.user_id == user_id)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    return db.execute(q).scalar_one_or_none()


def recent_runs(row: RosettaReport | None, hours: int = 24) -> list[str]:
    cutoff = (utcnow() - timedelta(hours=hours)).isoformat()
    return [r for r in ((row.runs or []) if row else []) if r > cutoff]


def generating(row: RosettaReport | None) -> bool:
    at = _aware(row.generating_at) if row else None
    return at is not None and utcnow() - at < timedelta(minutes=CLAIM_MINUTES)


def refresh_due(row: RosettaReport) -> bool:
    age = utcnow() - _aware(row.generated_at)
    return (row.stale and age > timedelta(hours=AUTO_REFRESH_MIN_HOURS)
            and len(recent_runs(row)) < MAX_RUNS_PER_DAY and not generating(row))


def _claim(db: Session, user_id: str) -> str:
    """Take the single generation slot of this member and count the run. Concurrent requests get 409."""
    if get_row(db, user_id) is None:
        try:
            with db.begin_nested():
                db.add(RosettaReport(user_id=user_id, state="new", items=[], runs=[]))
                db.flush()
        except IntegrityError:
            pass
    row = get_row(db, user_id, lock=True)
    if generating(row):
        raise HTTPException(status_code=409, detail="Your report is already being written. Look again in a minute.")
    if len(recent_runs(row)) >= MAX_RUNS_PER_DAY:
        raise HTTPException(status_code=429, detail="report regenerated too often; try again tomorrow")
    now = utcnow()
    row.generating_at, row.runs = now, [*recent_runs(row), now.isoformat()]
    db.flush()
    return now.isoformat()


def _release_claim(db: Session, user_id: str, stamp: str) -> None:
    """A run that produced nothing is not counted."""
    row = get_row(db, user_id, lock=True)
    if row is not None:
        row.generating_at = None
        row.runs = [r for r in row.runs or [] if r != stamp]
        db.flush()


def generate(db: Session, user_id: str, commit: Callable[[], None] | None = None) -> RosettaReport:
    """Write a new report. `commit` (passed by the route, which owns the transaction) is called before slow work so
    no database transaction or row lock is held while the model and the literature search answer."""
    if not search.available():
        raise HTTPException(status_code=503, detail=NOT_CONFIGURED)
    ctx = pipeline.gather(db, user_id)
    if not pipeline.has_material(ctx):
        raise HTTPException(status_code=422, detail="Add a short bio, an open question or your papers to your "
                                                    "profile first: there is nothing to work from yet.")
    stamp = _claim(db, user_id)
    if commit:
        commit()
    try:
        items, sent = pipeline.build_items(db, user_id, ctx, release=commit)
    except Exception:
        _release_claim(db, user_id, stamp)
        if commit:
            commit()
        raise
    row = get_row(db, user_id, lock=True)
    if row is None:  # the account or report was deleted while we worked
        raise HTTPException(status_code=404, detail="not found")
    row.items, row.sent_queries, row.profile_hash = items, sent, pipeline.profile_hash(ctx)
    row.stale, row.generated_at, row.generating_at = False, utcnow(), None
    row.state = "ok" if items else "no_matches"
    db.flush()
    return row


def _item_view(db: Session, user_id: str, item: dict[str, Any], verdicts: dict[str, str]) -> dict[str, Any]:
    out = {k: v for k, v in item.items() if k not in ("member_id", "author", "person")}
    person = None
    member_id = item.get("member_id")
    if member_id:
        vis = pipeline.shown_member(db, user_id, member_id)
        if vis:
            person = {"kind": "member", "user_id": member_id, "display_name": vis.get("display_name") or ""}
    out["person"] = person or item.get("author")
    out["feedback"] = verdicts.get(item.get("key", ""))
    return out


def state_dict(db: Session, user_id: str, error: str | None = None) -> dict[str, Any]:
    """What the screen needs, whatever stage the member is at."""
    ai, consent = ai_opted_in(db, user_id), search_consented(db, user_id)
    row = get_row(db, user_id)
    written = row is not None and row.state != "new"
    out: dict[str, Any] = {
        "report_id": None, "items": [], "stale": False, "generated_at": None, "state": "none", "sent_queries": [],
        "needs_ai_opt_in": not ai, "needs_search_consent": ai and not consent, "search_consent": consent,
        "search_notice": SEARCH_NOTICE, "search_available": search.available(), "generating": generating(row),
        "runs_left": max(0, MAX_RUNS_PER_DAY - len(recent_runs(row))), "error": error,
        "notice": OPT_IN_NOTICE if not ai else SEARCH_NOTICE if not consent else NOTICE,
    }
    if ai and written:  # without the AI opt-in nothing derived from the profile is shown
        verdicts = {f.item_key: f.verdict for f in db.scalars(
            select(RosettaFeedback).where(RosettaFeedback.user_id == user_id, RosettaFeedback.report_id == row.id))}
        out.update(report_dict(db, row, verdicts))
    return out


def report_dict(db: Session, row: RosettaReport, verdicts: dict[str, str] | None = None) -> dict[str, Any]:
    return {"report_id": row.id, "items": [_item_view(db, row.user_id, i, verdicts or {}) for i in row.items or []],
            "stale": row.stale, "generated_at": _aware(row.generated_at).isoformat(), "state": row.state,
            "sent_queries": row.sent_queries or []}


def add_feedback(db: Session, user_id: str, row: RosettaReport, item_key: str, verdict: str) -> RosettaFeedback:
    if item_key not in {i["key"] for i in row.items or []}:
        raise LookupError("item not in your report")
    q = select(RosettaFeedback).where(RosettaFeedback.report_id == row.id, RosettaFeedback.item_key == item_key,
                                      RosettaFeedback.user_id == user_id)
    fb = db.scalar(q)
    if fb is None:
        try:
            with db.begin_nested():
                fb = RosettaFeedback(user_id=user_id, report_id=row.id, item_key=item_key, verdict=verdict)
                db.add(fb)
                db.flush()
        except IntegrityError:
            fb = db.scalar(q)
    fb.verdict = verdict
    db.flush()
    return fb


def delete_report(db: Session, user_id: str) -> None:
    """Remove the report and feedback. The run count is kept so deleting does not reset the daily limit."""
    row = get_row(db, user_id, lock=True)
    db.execute(delete(RosettaFeedback).where(RosettaFeedback.user_id == user_id))
    if row is not None:
        row.items, row.sent_queries, row.state, row.stale, row.profile_hash = [], [], "new", False, ""
        row.generating_at = None
    db.flush()


def forget_member(db: Session, user_id: str) -> None:
    """A deleted account disappears from other members' stored reports (their id was the only thing kept)."""
    for row in db.scalars(select(RosettaReport)):
        if any(i.get("member_id") == user_id for i in row.items or []):
            row.items = [{**i, "member_id": None} if i.get("member_id") == user_id else i for i in row.items]
    db.flush()
