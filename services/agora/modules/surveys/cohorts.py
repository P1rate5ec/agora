"""Which answers may be counted, so that no change in the totals ever isolates one person.

Counted answers are numbered 1..H in arrival order (failed attention checks are not numbered). They fall in fixed
cohorts of BATCH; the newest cohort also takes the remainder (5 to 9 answers). A cohort is shown only if all of its
answers are still there, so a withdrawal or an account deletion removes a whole cohort, never a single answer.
While a survey is open the newest cohort is held back, so closing it also adds at least BATCH answers at once.
Group polls show nothing until closed.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Survey, SurveyResponse

BATCH = 5


def is_open(s: Survey) -> bool:
    return s.status in ("draft", "live", "paused", "in_review")


def _bounds(high: int) -> list[tuple[int, int]]:
    k = high // BATCH
    if k <= 1:
        return [(1, high)] if high else []
    return [(i * BATCH + 1, (i + 1) * BATCH) for i in range(k - 1)] + [((k - 1) * BATCH + 1, high)]


def counted(db: Session, s: Survey) -> list[SurveyResponse]:
    return list(db.scalars(select(SurveyResponse).where(
        SurveyResponse.survey_id == s.id, SurveyResponse.excluded.is_(False)).order_by(SurveyResponse.seq)))


def visible(db: Session, s: Survey) -> list[SurveyResponse]:
    """The answers that may appear in results and exports right now."""
    bounds = _bounds(s.response_seq)
    if is_open(s):
        if s.audience == "group":
            return []
        bounds = bounds[:-1]
    by_seq = {r.seq: r for r in counted(db, s)}
    out: list[SurveyResponse] = []
    for first, last in bounds:
        if all(i in by_seq for i in range(first, last + 1)):
            out.extend(by_seq[i] for i in range(first, last + 1))
    return out


def remove(db: Session, s: Survey, row: SurveyResponse) -> None:
    """Delete one answer set. While it has certainly never been part of any shown total, the newest answer takes
    its number; otherwise the gap stays and hides its cohort."""
    high = s.response_seq
    never_shown = is_open(s) and not row.excluded and row.seq > 0 and (
        s.audience == "group" or high < s.min_k + BATCH
        or (high % BATCH != 0 and row.seq > (high // BATCH - 1) * BATCH))
    db.delete(row)
    db.flush()
    if not never_shown:
        return
    if row.seq != high:
        newest = db.scalars(select(SurveyResponse).where(
            SurveyResponse.survey_id == s.id, SurveyResponse.seq == high)).first()
        if newest is None:
            return
        newest.seq = row.seq
    s.response_seq = high - 1
    db.flush()
