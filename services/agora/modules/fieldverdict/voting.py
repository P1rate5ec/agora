"""Blind match-ups. A judge has at most one open match-up per field: asking again returns the same one in the same order,
so nobody can redraw until a pair suits them, and a page refresh loses nothing."""
from __future__ import annotations

import random
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import service
from .blind import hide_names
from .models import Answer, FVModel, Matchup, Question
from .secrets_store import dec
from .settings import cfg

MAX_PER_DAY = 60  # votes and skips, per member
SKIP_REASONS = ("cannot_judge", "unclear", "identifies_someone")
OBJECTIONS_TO_PAUSE = 2  # different judges who say a question is unclear or names someone
_rng = random.SystemRandom()


def _used_today(db: Session, user_id: str) -> int:
    return db.scalar(select(func.count(Matchup.id)).where(
        Matchup.voter_id == user_id, Matchup.status.in_(("voted", "skipped")),
        Matchup.closed_at >= utcnow() - timedelta(days=1))) or 0


def left_today(db: Session, user_id: str) -> int:
    return max(0, cfg("VOTES_PER_DAY", MAX_PER_DAY) - _used_today(db, user_id))


def _open(db: Session, user_id: str, field: str) -> Matchup | None:
    return db.scalars(select(Matchup).where(Matchup.voter_id == user_id, Matchup.field == field,
                                            Matchup.status == "open")).first()


def next_matchup(db: Session, user_id: str, field: str, include_own: bool = False, rng: random.Random | None = None) -> dict:
    """The open match-up of this judge in this field, or a new one. 404 when nothing is left to judge."""
    field = service.norm_field(field)
    service.require_practitioner(db, user_id, field)
    service.void_conflicted(db, user_id)
    mu = _open(db, user_id, field)
    if mu is not None:
        q = db.get(Question, mu.question_id)
        if q is not None and q.status == "active" and service.aware(q.retire_at) > utcnow() and (
                include_own or q.owner_id != user_id):
            shown = _show(db, mu, q)
            if shown is not None:
                return shown
        mu.status, mu.closed_at = "void", utcnow()
        db.flush()
    if left_today(db, user_id) <= 0:
        raise HTTPException(status_code=429, detail="that is enough judging for one day; come back tomorrow")
    pick = _pick(db, user_id, field, include_own, rng or _rng)
    if pick is None:
        raise NotFound("no matchup available in this field right now")
    q, left, right = pick
    mu = Matchup(voter_id=user_id, field=field, question_id=q.id, left_answer_id=left.id, right_answer_id=right.id,
                 left_model_id=left.model_id, right_model_id=right.model_id, is_gold=q.is_gold, status="open",
                 counted=q.owner_id != user_id, pair_key=pair_key(left.id, right.id))
    try:
        with db.begin_nested():
            db.add(mu)
            db.flush()
    except IntegrityError:  # the same judge asked twice at once: both requests get the one that was stored first
        mu = _open(db, user_id, field)
        if mu is None:
            raise Conflict("please try again") from None
        q = db.get(Question, mu.question_id)
    shown = _show(db, mu, q)
    if shown is None:
        raise NotFound("no matchup available in this field right now")
    return shown


def pair_key(a: str, b: str) -> str:
    return ":".join(sorted((a, b)))[:80]


def _pick(db: Session, user_id: str, field: str, include_own: bool, rng: random.Random) -> tuple[Question, Answer, Answer] | None:
    q_rows = select(Question).where(Question.field == field, Question.status == "active", Question.retire_at > utcnow())
    if not include_own:
        q_rows = q_rows.where(Question.owner_id != user_id)
    qs = [q for q in db.scalars(q_rows.order_by(Question.id)) if not (q.is_gold and q.owner_id == user_id)]
    if not qs:
        return None
    vendor_of = {m.id: service.vendor_key(m.vendor) for m in db.scalars(select(FVModel).where(FVModel.active.is_(True)))}
    clash = service.conflicts_of(db, {user_id} | {q.owner_id for q in qs})
    done = set(db.scalars(select(Matchup.pair_key).where(Matchup.voter_id == user_id, Matchup.pair_key.is_not(None))))
    by_q: dict[str, list[Answer]] = {}
    for a in db.scalars(select(Answer).where(Answer.question_id.in_([q.id for q in qs])).order_by(Answer.id)):
        by_q.setdefault(a.question_id, []).append(a)
    rng.shuffle(qs)
    for q in qs:
        # neither the judge nor the person who wrote the question may have a stake in a model that is compared
        bad = clash[user_id] | clash[q.owner_id]
        real = [a for a in by_q.get(q.id, []) if a.model_id in vendor_of and vendor_of[a.model_id] not in bad]
        decoys = [a for a in by_q.get(q.id, []) if a.model_id == service.DECOY]
        pairs = ([(r, d) for r in real for d in decoys] if q.is_gold else
                 [(x, y) for i, x in enumerate(real) for y in real[i + 1:]])
        pairs = [p for p in pairs if pair_key(p[0].id, p[1].id) not in done]
        if pairs:
            left, right = rng.choice(pairs)
            return (q, right, left) if rng.random() < 0.5 else (q, left, right)
    return None


def _show(db: Session, mu: Matchup, q: Question) -> dict | None:
    """What a judge sees. Nothing here says which models answered, or that a question is a check."""
    left, right = db.get(Answer, mu.left_answer_id), db.get(Answer, mu.right_answer_id)
    if left is None or right is None:
        return None
    names = [n for m in db.scalars(select(FVModel)) for n in (m.label, m.vendor, m.model_name) if n]
    a, b = (hide_names(dec(x.nonce, x.ciphertext, x.id), names) for x in (left, right))
    text = dec(q.nonce, q.ciphertext, q.id)
    if not (a and b and text):
        return None
    return {"matchup_id": mu.id, "question_id": q.id, "field": mu.field, "question": text, "answer_a": a, "answer_b": b,
            "yours": q.owner_id == mu.voter_id}


def _locked(db: Session, user_id: str, matchup_id: str) -> Matchup:
    mu = db.scalars(select(Matchup).where(Matchup.id == matchup_id, Matchup.voter_id == user_id).with_for_update()
                    .execution_options(populate_existing=True)).first()
    if mu is None:
        raise NotFound("matchup not found")
    if mu.status == "voted":
        raise Conflict("already voted")
    if mu.status != "open":
        raise Conflict("this match-up is no longer open")
    return mu


def vote(db: Session, user_id: str, matchup_id: str, choice: str) -> Matchup:
    if choice not in ("A", "B", "tie"):
        raise BadRequest("choice must be A, B or tie")
    mu = _locked(db, user_id, matchup_id)
    service.require_practitioner(db, user_id, mu.field)
    vendor_of = {m.id: service.vendor_key(m.vendor) for m in db.scalars(select(FVModel))}
    if {vendor_of.get(mu.left_model_id), vendor_of.get(mu.right_model_id)} & service.conflicted_vendors(db, user_id):
        # says nothing about which side it was; asking for the next match-up withdraws this one
        raise Conflict("this match-up is no longer open")
    mu.choice, mu.status, mu.closed_at = choice, "voted", utcnow()
    if mu.is_gold:
        mu.gold_passed = choice == ("B" if mu.left_model_id == service.DECOY else "A")
    events.publish(db, "fieldverdict.voted", {"field": mu.field})
    db.flush()
    return mu


def skip(db: Session, user_id: str, matchup_id: str, reason: str) -> Matchup:
    """Pass on a match-up for good. When two judges say the question is unclear or names someone, it is paused."""
    if reason not in SKIP_REASONS:
        raise BadRequest("choose a reason")
    mu = _locked(db, user_id, matchup_id)
    mu.status, mu.skip_reason, mu.closed_at = "skipped", reason, utcnow()
    db.flush()
    if reason != "cannot_judge":
        q = db.scalars(select(Question).where(Question.id == mu.question_id).with_for_update()
                       .execution_options(populate_existing=True)).first()
        against = db.scalar(select(func.count(func.distinct(Matchup.voter_id))).where(
            Matchup.question_id == mu.question_id, Matchup.status == "skipped",
            Matchup.skip_reason.in_(SKIP_REASONS[1:]))) or 0
        if q is not None and q.status == "active" and against >= OBJECTIONS_TO_PAUSE:
            service.end_question(db, q, "paused")
            notify(db, q.owner_id, "fieldverdict.question_paused", "One of your questions is paused",
                   "Two judges said it is unclear or names someone. It is no longer shown. You can retire it and add a clearer one.",
                   {"question_id": q.id})
    return mu
