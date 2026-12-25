"""Which answers may be counted, so that no change in the totals ever isolates one person.

Counted answers are numbered 1..H (failed attention checks are not numbered). They fall in fixed cohorts of
`batch(survey)` answers: never fewer than the survey's own minimum, so every update hides people in a crowd at least
as large as the first one did. The newest cohort also takes the remainder. A cohort is shown only if all of its answers
are still there: a withdrawal or an account deletion removes a whole cohort, never a single answer. While a survey is
open the newest cohort is held back, so closing it also adds a whole cohort at once. Group polls show nothing until
closed. Answers that were never shown are shuffled among themselves on every new answer, so their numbers do not say
who came first.

Optional questions get the same protection one by one (`values_for`): cohorts are joined until at least BATCH people
have answered that question, and what is left over stays hidden. An answer removed from a shown cohort leaves a blank
placeholder that only records which questions had an answer, so the joins never move.
"""
from __future__ import annotations

import secrets
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from agora.core.ids import new_id

from .models import Survey, SurveyResponse

BATCH = 5
GONE = "gone:"  # respondent_tag of a placeholder: random, linked to nobody


def quiet(s: Survey) -> None:
    """Call with every change to a counter: `updated_at` must not record when somebody answered or reacted."""
    flag_modified(s, "updated_at")


def batch(s: Survey) -> int:
    return max(BATCH, s.min_k) if s.audience == "agora" else BATCH


def is_open(s: Survey) -> bool:
    return s.status in ("draft", "live", "paused", "in_review")


def _bounds(high: int, size: int) -> list[tuple[int, int]]:
    k = high // size
    if k <= 1:
        return [(1, high)] if high else []
    return [(i * size + 1, (i + 1) * size) for i in range(k - 1)] + [((k - 1) * size + 1, high)]


def _numbered(db: Session, s: Survey) -> list[SurveyResponse]:
    return list(db.scalars(select(SurveyResponse).where(
        SurveyResponse.survey_id == s.id, SurveyResponse.excluded.is_(False)).order_by(SurveyResponse.seq)))


def _gone(r: SurveyResponse) -> bool:
    return r.respondent_tag.startswith(GONE)


def counted(db: Session, s: Survey) -> list[SurveyResponse]:
    return [r for r in _numbered(db, s) if not _gone(r)]


def released(db: Session, s: Survey) -> list[list[SurveyResponse]]:
    """The cohorts whose turn has come, placeholders included (a cohort with one is hidden)."""
    size = batch(s)
    bounds = _bounds(s.response_seq, size)
    if is_open(s):
        bounds = [] if s.audience == "group" else bounds[:-1]
    by_seq = {r.seq: r for r in _numbered(db, s)}
    return [[by_seq[i] for i in range(first, last + 1) if i in by_seq] for first, last in bounds]


def visible(cohorts: list[list[SurveyResponse]]) -> list[SurveyResponse]:
    """The answers that may appear in results and exports right now."""
    return [r for c in cohorts if not any(_gone(r) for r in c) for r in c]


def values_for(s: Survey, cohorts: list[list[SurveyResponse]], qid: str) -> tuple[list[Any], bool]:
    """(answers to one question that may be shown, whether some are held back)."""
    blocks: list[list[SurveyResponse]] = []
    block: list[SurveyResponse] = []
    for c in cohorts:
        block = block + c
        if sum(qid in r.answers for r in block) >= BATCH:
            blocks.append(block)
            block = []
    if block and blocks and s.audience == "group":  # shown once, after closing: the rest can join the last block
        blocks[-1] = blocks[-1] + block
        block = []
    held = any(qid in r.answers for r in block)
    out: list[Any] = []
    for b in blocks:
        if any(_gone(r) for r in b):
            held = True
        else:
            out.extend(r.answers[qid] for r in b if qid in r.answers)
    return out, held


def _first_unshown(s: Survey) -> int:
    """Answers from this number on have certainly never been part of any total."""
    if s.audience == "group":
        return 1
    return max(0, s.response_seq // batch(s) - 1) * batch(s) + 1


def add(db: Session, s: Survey, tag: str, answers: dict[str, Any], excluded: bool) -> None:
    """Store one answer set. The caller holds the survey's row lock."""
    seq = 0
    if not excluded:
        start = _first_unshown(s)
        s.response_seq += 1
        quiet(s)
        seq = start + secrets.randbelow(s.response_seq - start + 1)
        if seq != s.response_seq:  # take a random never-shown place; whoever had it moves to the end
            other = db.scalars(select(SurveyResponse).where(
                SurveyResponse.survey_id == s.id, SurveyResponse.seq == seq,
                SurveyResponse.excluded.is_(False))).first()
            if other is None or _gone(other):
                seq = s.response_seq
            else:
                other.seq = s.response_seq
    db.add(SurveyResponse(survey_id=s.id, respondent_tag=tag, seq=seq, answers=answers, excluded=excluded))
    db.flush()


def remove(db: Session, s: Survey, row: SurveyResponse) -> None:
    """Delete one answer set. While it has certainly never been part of any shown total, the newest answer takes
    its number; otherwise a blank placeholder keeps the gap and hides its cohort."""
    high, size = s.response_seq, batch(s)
    if row.excluded:
        db.delete(row)
        db.flush()
        return
    # At an exact multiple the cohort before the newest has just been shown: renumbering would pull it back.
    repack = is_open(s) and row.seq >= _first_unshown(s) and (
        s.audience == "group" or high < 2 * size or high % size != 0)
    newest = None
    if repack and row.seq != high:
        newest = db.scalars(select(SurveyResponse).where(
            SurveyResponse.survey_id == s.id, SurveyResponse.seq == high, SurveyResponse.excluded.is_(False))).first()
    if repack and (row.seq == high or newest is not None):
        seq = row.seq
        db.delete(row)
        db.flush()
        if newest is not None:
            newest.seq = seq
        s.response_seq = high - 1
        quiet(s)
    else:
        _blank(row)
    db.flush()


def _blank(row: SurveyResponse) -> None:
    row.respondent_tag = GONE + new_id()
    row.answers = dict.fromkeys(row.answers)


def mode_share(values: list[Any]) -> int:
    seen: dict[Any, int] = defaultdict(int)
    for v in values:
        seen[v] += 1
    return max(seen.values(), default=0)
