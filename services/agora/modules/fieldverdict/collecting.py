"""Collecting the models' answers. Staff ask for a field; the worker does the calls, one at a time, so no request waits
and one failing model never stops the others. Questions go only to active models whose terms say no training and no
retention (`zero_retention`)."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest
from agora.core.ids import utcnow
from agora.jobs import commit_point

from . import service
from .models import Answer, Collection, FVModel, Question
from .runners import _overrides, is_fake, problem, runner_for
from .secrets_store import dec

log = logging.getLogger("agora.fieldverdict.collecting")
TICK_SECONDS = 240.0
MAX_FAILURES = 3  # per model and collection
GIVE_UP_AFTER = timedelta(hours=24)


def pending(db: Session, field: str) -> list[tuple[Question, FVModel]]:
    models = list(db.scalars(select(FVModel).where(FVModel.active.is_(True), FVModel.zero_retention.is_(True))
                             .order_by(FVModel.id)))
    qs = list(db.scalars(select(Question).where(Question.field == field, Question.status == "active",
                                                Question.retire_at > utcnow()).order_by(Question.created_at, Question.id)))
    have = {(q, m) for q, m in db.execute(select(Answer.question_id, Answer.model_id)
                                          .where(Answer.question_id.in_([q.id for q in qs])))}
    return [(q, m) for q in qs for m in models if (q.id, m.id) not in have]


def _still_wanted(db: Session, q: Question, m: FVModel) -> bool:
    """A pass can take minutes: is the question still live, and may this model still get it?"""
    db.refresh(q)
    db.refresh(m)
    return q.status == "active" and m.active and m.zero_retention


def answer_one(db: Session, q: Question, m: FVModel) -> bool:
    """Ask one model one question and store the answer. False: it gave none (nothing is stored, nothing is made up)."""
    runner = runner_for(db, m)
    text = dec(q.nonce, q.ciphertext, q.id)
    if not text:
        return False
    out = str(runner.answer(text) or "").strip()
    if not out:
        return False
    live = db.scalars(select(Question).where(Question.id == q.id).with_for_update()
                      .execution_options(populate_existing=True)).first()
    if live is None or live.status != "active" or db.scalar(
            select(Answer.id).where(Answer.question_id == q.id, Answer.model_id == m.id)):
        return False  # retired, or answered by another worker, while the model was thinking
    service.store_answer(db, q.id, m.id, out)
    return True


def _instant(m: FVModel) -> bool:
    return is_fake(m.provider) or getattr(_overrides.get(m.provider), "instant", False)


def request_collection(db: Session, field: str, staff_id: str) -> dict:
    """Test models answer now; every real model is left to the worker (`queued` = answers still to come)."""
    field = service.norm_field(field)
    if not field:
        raise BadRequest("name a field")
    made = collect_answers(db, field, only_instant=True)
    left = [(q, m) for q, m in pending(db, field) if not _instant(m)]
    if not left:
        return {"answers_created": made}
    open_row = db.scalars(select(Collection).where(Collection.field == field, Collection.status == "queued")
                          .with_for_update()).first()
    if open_row is None:
        db.add(Collection(field=field, requested_by=staff_id, failures={}))
        db.flush()
    stuck = sorted({f"{m.label}: {why}" for _q, m in left if (why := problem(m))})
    out = {"answers_created": made, "queued": sum(1 for _q, m in left if not problem(m))}
    return {**out, "problems": stuck} if stuck else out


def collect_answers(db: Session, field: str, only_instant: bool = False) -> int:
    """Every missing answer of a field, now. A model that fails is skipped for this call."""
    made, down = 0, set()
    for q, m in pending(db, service.norm_field(field)):
        if m.id in down or (only_instant and not _instant(m)):
            continue
        try:
            made += answer_one(db, q, m)
        except Exception as exc:  # noqa: BLE001 - one model down must not stop the others
            log.warning("model answer failed (%s)", type(exc).__name__)
            down.add(m.id)
    return made


def collect_due(db: Session, now: datetime | None = None) -> int:
    """Job: work through queued collections for at most TICK_SECONDS. Returns answers stored."""
    start, made = time.monotonic(), 0
    for cid in list(db.scalars(select(Collection.id).where(Collection.status == "queued").order_by(Collection.created_at))):
        made += _work(db, cid, now or utcnow(), start)
    return made


def _work(db: Session, cid: str, now: datetime, start: float) -> int:
    c, made = db.get(Collection, cid), 0
    if c is None:
        return 0
    failures: dict[str, int] = dict(c.failures or {})
    todo = pending(db, c.field)
    down: set[str] = set()
    left = False
    for q, m in todo:
        if failures.get(m.id, 0) >= MAX_FAILURES or m.id in down:
            continue
        if time.monotonic() - start >= TICK_SECONDS:
            left = True
            break
        commit_point(db)
        if not _still_wanted(db, q, m):
            continue
        commit_point(db)  # no transaction stays open while the model thinks
        try:
            ok = answer_one(db, q, m)
        except Exception as exc:  # noqa: BLE001 - recorded per model, never with the provider's text
            log.warning("model answer failed (%s)", type(exc).__name__)
            ok = False
        if ok:
            made += 1
            failures.pop(m.id, None)
        else:
            failures[m.id] = failures.get(m.id, 0) + 1
            down.add(m.id)  # try this model again on the next tick
            left = left or failures[m.id] < MAX_FAILURES
        c.made, c.failures = c.made + int(ok), dict(failures)
        commit_point(db)
    if not left or now - service.aware(c.created_at) > GIVE_UP_AFTER:
        stuck = [m.label for m in db.scalars(select(FVModel).where(FVModel.id.in_(list(failures))))]
        c.status = "failed" if stuck and not c.made else "done"
        c.note = (f"No answer from: {', '.join(sorted(stuck))}." if stuck else "")[:300]
    db.flush()
    return made


def collections(db: Session, limit: int = 20) -> list[dict]:
    rows = db.scalars(select(Collection).order_by(Collection.created_at.desc(), Collection.id).limit(limit))
    return [{"id": c.id, "field": c.field, "status": c.status, "answers": c.made, "note": c.note,
             "created_at": service.aware(c.created_at).isoformat()} for c in rows]


