"""Building the tally the asker sees, and the worker job around it.

A tally is a snapshot. It is made or replaced only at a daily moment (UTC midnight) and only when at least K groups
have answered since the last one. So an asker who looks every minute learns nothing in between, can never tie one
answer or note to one moment, and never sees fewer than K new answers at once. Answers left over at the end (fewer
than K) are deleted unseen.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import Group
from agora.core.notify import notify
from agora.jobs import each_item

from . import routing, rules, service
from .models import TallyAnswer, TallyDelivery, TallyGroupSettings, TallyQuestion
from .rules import OUTCOMES

log = logging.getLogger("agora.tally")
BATCH = 200


def _summary(tried: int, outcomes: dict[str, int]) -> str:
    parts = [f"{tried} tried"]
    if outcomes["could_not_reproduce"]:
        parts.append(f"{outcomes['could_not_reproduce']} couldn't reproduce it")
    if outcomes["worked"]:
        parts.append(f"{outcomes['worked']} got it to work")
    if outcomes["mixed"]:
        parts.append(f"{outcomes['mixed']} had mixed results")
    return ", ".join(parts)


def snapshot(answers: list[TallyAnswer]) -> dict[str, Any]:
    full = [a for a in answers if a.kind == "answer"]
    outcomes = {o: sum(1 for a in full if a.outcome == o) for o in OUTCOMES}
    tried = sum(1 for a in full if a.tried is True)
    return {"responded": len(answers), "tried": tried, "not_tried": sum(1 for a in full if a.tried is False),
            "outcomes": outcomes, "just_counted": sum(1 for a in answers if a.kind == "count"),
            "notes": sorted(a.note for a in full if a.note),  # sorted: the order says nothing about who or when
            "summary": _summary(tried, outcomes)}


def look(db: Session, question_id: str, now: datetime) -> None:
    """The daily look at one question: end it when its time is up, refresh the snapshot if K more groups answered,
    and clean up after a question that has ended."""
    q = rules.lock_question(db, question_id)
    if q is None or q.next_look_at is None or rules.aware(q.next_look_at) > now:
        return
    if q.status == "open" and rules.aware(q.expires_at) <= now:
        service.end(db, q)
    answers = list(db.execute(select(TallyAnswer).where(TallyAnswer.question_id == q.id)).scalars())
    first = q.shown is None
    changed = len(answers) - q.shown_count >= q.k
    if changed:
        q.shown, q.shown_count, q.shown_at = snapshot(answers), len(answers), now
    ended = q.status != "open"
    if ended:
        q.next_look_at = None
        db.execute(delete(TallyAnswer).where(TallyAnswer.question_id == q.id))  # the snapshot is all that is kept
    else:
        q.next_look_at = rules.next_midnight(now)
    db.flush()
    data = {"question_id": q.id, "link": "/has-anyone-tried?view=mine"}
    if changed:
        notify(db, q.asker_id, "tally.released", "Your tally is ready" if first else "Your tally has new answers",
               "Enough groups responded to show the tally." if first else "More groups responded to your question.", data)
    elif ended and first:
        notify(db, q.asker_id, "tally.ended", "Your question has ended", "Too few groups answered to show a tally.", data)


def _purge(db: Session, now: datetime) -> None:
    """Inbox rows of questions that ended a while ago, and undecided ones of groups that closed or opted out."""
    old = select(TallyQuestion.id).where(TallyQuestion.status != "open",
                                         TallyQuestion.closed_at < now - timedelta(days=rules.KEEP_DECIDED_DAYS))
    db.execute(delete(TallyDelivery).where(TallyDelivery.question_id.in_(old)).execution_options(synchronize_session=False))
    gone = select(Group.id).where((Group.status != "open") | exists().where(
        TallyGroupSettings.group_id == Group.id, TallyGroupSettings.opted_out.is_(True)))
    db.execute(delete(TallyDelivery).where(TallyDelivery.status.in_(rules.UNDECIDED), TallyDelivery.group_id.in_(gone))
               .execution_options(synchronize_session=False))


def tick(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Every minute: index changed groups, send out new questions, look at those that are due. Bounded per run; one
    failing question never stops the others and is tried again next time."""
    now = rules.aware(now or utcnow())
    ready = False
    with each_item(db, "tally index"):
        ready = routing.reindex_stale(db) < routing.INDEX_BATCH
    # While groups are still missing from the index (just switched on, new model) questions wait: going out now would
    # skip groups for good.
    new = [] if not ready else db.execute(select(TallyQuestion.id).where(TallyQuestion.status == "open", TallyQuestion.routed_at.is_(None))
                     .order_by(TallyQuestion.created_at).limit(BATCH)).scalars().all()
    for qid in new:
        with each_item(db, "tally route"):
            routing.route(db, qid, now)
    due = db.execute(select(TallyQuestion.id).where(TallyQuestion.next_look_at <= now)
                     .order_by(TallyQuestion.next_look_at).limit(BATCH)).scalars().all()
    for qid in due:
        with each_item(db, "tally look"):
            look(db, qid, now)
    with each_item(db, "tally purge"):
        _purge(db, now)
    return {"sent": len(new), "looked_at": len(due)}


def purge_expired(db: Session, now: datetime | None = None) -> int:
    """The deleting half of `tick`: nothing is sent out, and questions that still run are left alone."""
    now = rules.aware(now or utcnow())
    over = db.execute(select(TallyQuestion.id).where(
        TallyQuestion.next_look_at <= now, (TallyQuestion.status != "open") | (TallyQuestion.expires_at <= now))
        .order_by(TallyQuestion.next_look_at).limit(BATCH)).scalars().all()
    for qid in over:
        with each_item(db, "tally end"):
            look(db, qid, now)
    with each_item(db, "tally purge"):
        _purge(db, now)
    return len(over)
