"""The public ranking of a field. Recomputed at most once a day and stored, so nobody can watch a rating move after a
single vote and work out what was compared, and an open page never costs a computation."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import rating, service
from .models import Board, FVModel, Matchup
from .settings import cfg

MAX_AGE = timedelta(hours=24)
VOTES_PER_JUDGE = 50  # beyond this a judge's votes are scaled down, so one busy person cannot set the ranking
GOLD_TRUST_VOTES = 3  # a check question counts once this many judges answered it ...
GOLD_TRUST_PASS = 0.7  # ... and this share saw through it (otherwise the check itself is doubtful)


def _voted(db: Session, field: str, gold: bool) -> list[Matchup]:
    return list(db.scalars(select(Matchup).where(Matchup.field == field, Matchup.status == "voted",
                                                 Matchup.is_gold.is_(gold), Matchup.counted.is_(True))
                           .order_by(Matchup.id)))


def gold_results(db: Session, field: str) -> dict[str, list[bool]]:
    """{judge: passed/failed on check questions}, only for checks most judges passed: a check with a debatable "wrong"
    answer must not get honest judges thrown out."""
    by_q: dict[str, list[Matchup]] = {}
    for mu in _voted(db, field, gold=True):
        by_q.setdefault(mu.question_id, []).append(mu)
    out: dict[str, list[bool]] = {}
    for rows in by_q.values():
        judges = {m.voter_id for m in rows}
        if len(judges) >= GOLD_TRUST_VOTES and sum(bool(m.gold_passed) for m in rows) / len(rows) >= GOLD_TRUST_PASS:
            for m in rows:
                out.setdefault(m.voter_id, []).append(bool(m.gold_passed))
    return out


def voter_quality(db: Session, field: str) -> dict[str, float]:
    return {v: sum(s) / len(s) for v, s in gold_results(db, field).items()}


def compute(db: Session, field: str) -> dict:
    """The ranking from today's votes. Aggregates only."""
    min_gold, min_pass = cfg("MIN_GOLD", 3), cfg("MIN_GOLD_PASS_PCT", 70) / 100
    failed = {v for v, s in gold_results(db, field).items() if len(s) >= min_gold and sum(s) / len(s) < min_pass}
    rows = [m for m in _voted(db, field, gold=False) if m.voter_id not in failed]
    models = {m.id: m for m in db.scalars(select(FVModel))}
    clash = service.conflicts_of(db, {m.voter_id for m in rows})
    by_judge: dict[str, list[rating.Vote]] = {}
    judges_of: dict[str, set[str]] = {}
    n_of: dict[str, int] = {}
    for mu in rows:
        pair = (mu.left_model_id, mu.right_model_id)
        if any(m not in models or service.vendor_key(models[m].vendor) in clash[mu.voter_id] for m in pair):
            continue
        by_judge.setdefault(mu.voter_id, []).append((*pair, {"A": 1.0, "B": 0.0}.get(mu.choice or "", 0.5)))
        for m in pair:
            judges_of.setdefault(m, set()).add(mu.voter_id)
            n_of[m] = n_of.get(m, 0) + 1
    out = {"field": field, "voters": len(by_judge), "votes": sum(len(v) for v in by_judge.values()), "published": False,
           "models": [], "waiting": [], "min_voters": cfg("MIN_VOTERS", 30), "min_votes_per_model": cfg("MIN_VOTES", 30)}
    if not by_judge or out["voters"] < out["min_voters"]:
        return out
    tallies = [rating.tally(v, min(1.0, VOTES_PER_JUDGE / len(v))) for _j, v in sorted(by_judge.items())]
    pairs = rating.merge(tallies)
    linked = rating.main_component(pairs)
    enough = {m for m in linked if n_of[m] >= out["min_votes_per_model"]
              and len(judges_of[m]) >= min(5, out["min_voters"]) and models[m].active}
    scores, ci = rating.fit_pairs(pairs), rating.bootstrap(tallies)
    ranked = sorted(enough, key=lambda m: (-scores[m], models[m].label))
    shown = {m: ci.get(m, (scores[m], scores[m])) for m in ranked}
    out["published"] = bool(ranked)
    out["models"] = [{"rank": i + 1, "rank_range": list(rating.rank_range(m, shown)), "model": models[m].label,
                      "vendor": models[m].vendor, "rating": round(scores[m]), "ci": [round(x) for x in shown[m]],
                      "votes": n_of[m], "voters": len(judges_of[m])} for i, m in enumerate(ranked)]
    out["waiting"] = sorted(models[m].label for m in n_of if m not in enough and models[m].active)
    return out


def _with_times(row_data: dict, at: datetime) -> dict:
    return {**row_data, "computed_at": service.aware(at).isoformat(),
            "next_update_at": (service.aware(at) + MAX_AGE).isoformat()}


def leaderboard(db: Session, field: str) -> dict:
    """The stored ranking; computed when there is none yet or it is over a day old (the job normally does that)."""
    field = service.norm_field(field)
    row = db.scalars(select(Board).where(Board.field == field)).first()
    if row is not None and utcnow() - service.aware(row.computed_at) < MAX_AGE:
        return _with_times(row.data, row.computed_at)
    data = compute(db, field)
    if row is None and not data["votes"]:
        return {**data, "computed_at": None, "next_update_at": None}  # an unknown field leaves no row behind
    return _store(db, field, data)


def _store(db: Session, field: str, data: dict) -> dict:
    now = utcnow()
    row = db.scalars(select(Board).where(Board.field == field).with_for_update()).first()
    if row is None:
        try:
            with db.begin_nested():
                db.add(Board(field=field, data=data, computed_at=now))
                db.flush()
            return _with_times(data, now)
        except IntegrityError:  # another request stored it first
            row = db.scalars(select(Board).where(Board.field == field)).one()
            return _with_times(row.data, row.computed_at)
    row.data, row.computed_at = data, now
    db.flush()
    return _with_times(data, now)


def refresh(db: Session, now: datetime | None = None) -> int:
    """Job: recompute rankings older than a day, and make the first one of every field with votes."""
    at = now or utcnow()
    fields = set(db.scalars(select(Matchup.field).where(Matchup.status == "voted").distinct()))
    fresh = {b.field for b in db.scalars(select(Board)) if at - service.aware(b.computed_at) < MAX_AGE}
    for f in sorted(fields - fresh):
        _store(db, f, compute(db, f))
    return len(fields - fresh)


def fields(db: Session) -> list[dict]:
    """Every field with a stored ranking (public)."""
    return [{"field": b.field, "published": bool(b.data.get("published")), "voters": b.data.get("voters", 0),
             "votes": b.data.get("votes", 0), "models": len(b.data.get("models", [])),
             "computed_at": service.aware(b.computed_at).isoformat()}
            for b in db.scalars(select(Board).order_by(Board.field).limit(300))]
