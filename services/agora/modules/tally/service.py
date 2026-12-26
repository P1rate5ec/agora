"""The asker's side: ask, look, close, withdraw. Answers appear only through `releases.py`."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import rules, wording
from .models import TallyAnswer, TallyDelivery, TallyQuestion, TallyResponder
from .rules import DEFAULT_K, MAX_K, MIN_K


def _clean_tags(tags: list[str]) -> list[str]:
    return list(dict.fromkeys(t.strip()[:60] for t in tags if t.strip()))[:10]


def ask(db: Session, asker_id: str, text: str, tags: list[str], k: int = DEFAULT_K, wording_ok: bool = False,
        replaces: str | None = None) -> TallyQuestion:
    """Record the question; the worker sends it out (`routing.route`). `replaces` withdraws an earlier question of the
    same asker in the same step: a question that groups may have answered is never reworded under them."""
    from agora.modules.moderation import api as moderation

    text, tags = text.strip(), _clean_tags(tags)
    if len(text) < 10:
        raise BadRequest("question too short")
    if not MIN_K <= k <= MAX_K:
        raise BadRequest(f"k must be between {MIN_K} and {MAX_K}")
    rules.check_text(" ".join([text, *tags]), "question")
    wording.require_ok(wording.flags(" ; ".join([text, *tags])), wording_ok)
    if replaces:
        withdraw(db, replaces, asker_id)
    if not moderation.allow_action(db, asker_id, "tally.ask", rules.ASKS_PER_DAY, rules.DAY):
        raise HTTPException(status_code=429, detail=f"You can ask at most {rules.ASKS_PER_DAY} questions a day. Try again tomorrow.")
    # After the per-person lock of `allow_action`: a double click cannot send the same question twice.
    if db.execute(select(TallyQuestion.id).where(TallyQuestion.asker_id == asker_id, TallyQuestion.status == "open",
                                                 TallyQuestion.text == text).limit(1)).first():
        raise Conflict("you already have this question open")
    now = utcnow()
    q = TallyQuestion(asker_id=asker_id, text=text, tags=tags, k=k, status="open", created_at=now,
                      next_look_at=rules.next_midnight(now + timedelta(hours=rules.FIRST_LOOK_HOURS)),
                      expires_at=rules.next_midnight(now + timedelta(days=rules.OPEN_DAYS)))
    db.add(q)
    db.flush()
    return q


def _mine(db: Session, question_id: str, user_id: str, lock: bool = False) -> TallyQuestion:
    q = rules.lock_question(db, question_id) if lock else db.get(TallyQuestion, question_id)
    if q is None or q.asker_id != user_id:
        raise NotFound("question not found")
    return q


def view(q: TallyQuestion) -> dict[str, Any]:
    """What the asker sees. Only the last snapshot, only dates, and the same words whether nobody or many groups
    were asked."""
    shown = q.shown or None
    ended = q.status != "open" and q.next_look_at is None
    if shown:
        state = "closed" if ended else ("closing" if q.status != "open" else "released")
        message = ("This question has ended. This is the final tally." if ended else
                   f"The tally changes at most once a day, and only after at least {q.k} more groups have answered.")
    elif ended:
        state, message = "no_tally", "This question has ended. Too few groups answered to show a tally."
    elif q.status != "open":
        state, message = "closing", "No more answers are taken. If enough groups answered, the tally appears within a day."
    else:
        state, message = "waiting", f"The tally is shown once at least {q.k} groups have responded, checked once a day."
    out: dict[str, Any] = {
        "id": q.id, "text": q.text, "tags": q.tags, "k": q.k, "status": q.status, "state": state, "message": message,
        "released": bool(shown), "created_at": rules.aware(q.created_at).isoformat(),
        "ends_on": rules.day_of(q.expires_at) if q.status == "open" else rules.day_of(q.closed_at),
        "updated_on": rules.day_of(q.shown_at)}
    if shown:
        out.update(shown)
    return out


def question_view(db: Session, question_id: str, user_id: str) -> dict[str, Any]:
    return view(_mine(db, question_id, user_id))


def my_questions(db: Session, user_id: str, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    qs = db.execute(select(TallyQuestion).where(TallyQuestion.asker_id == user_id)
                    .order_by(TallyQuestion.created_at.desc(), TallyQuestion.id).limit(limit).offset(offset)).scalars()
    return [view(q) for q in qs]


def end(db: Session, q: TallyQuestion) -> None:
    """Take no more answers. What was answered so far waits for the next daily look, so ending a question early
    cannot be used to see a tally sooner. Caller holds the question lock."""
    now = utcnow()
    q.status, q.closed_at = "closed", now
    q.next_look_at = rules.next_midnight(now)
    db.execute(delete(TallyDelivery).where(TallyDelivery.question_id == q.id, TallyDelivery.status.in_(rules.UNDECIDED)))
    db.execute(delete(TallyResponder).where(TallyResponder.question_id == q.id))
    db.flush()


def close(db: Session, question_id: str, user_id: str) -> dict[str, Any]:
    q = _mine(db, question_id, user_id, lock=True)
    if q.status != "open":
        raise Conflict("this question has already ended")
    end(db, q)
    return view(q)


def erase(db: Session, question_ids: list[str]) -> None:
    if not question_ids:
        return
    for model in (TallyAnswer, TallyResponder, TallyDelivery):
        db.execute(delete(model).where(model.question_id.in_(question_ids)))
    db.execute(delete(TallyQuestion).where(TallyQuestion.id.in_(question_ids)))
    db.flush()


def withdraw(db: Session, question_id: str, user_id: str) -> None:
    """Delete the question, its inbox rows and every answer, at any time."""
    q = _mine(db, question_id, user_id, lock=True)
    db.expunge(q)
    erase(db, [question_id])
