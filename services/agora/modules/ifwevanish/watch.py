"""The clock (hourly job). Rules that keep it from releasing something by mistake:

1. No step without a warning that arrived. A missed check-in counts, and a waiting period ends, only NOTICE after a
   warning was really stored for at least one of the depositor's people. If notices fail, everything waits.
2. No step after a gap. If the job did not run for more than GAP (worker down, feature switched off, or a clock that
   jumped), it warns again and waits HOLD before moving on. A clock that went back resets what a wrong clock wrote.
3. One deposit at a time, row-locked, in its own savepoint: one bad row stops nobody else's.
4. If Agora itself banned everyone who could check in, silence proves nothing: the check-in clock waits. A release
   agent or recipient can still report that the depositor is gone.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import material, people
from .common import aware, day_words, emit, enabled, locked, record, tell
from .models import IwvDeposit
from .release import open_trigger
from .service import LIVE, back_to_active

DAY = timedelta(days=1)
GAP, SKEW = DAY, timedelta(minutes=10)
NOTICE = HOLD = timedelta(days=3)
AGENTS_AGAIN = timedelta(days=7)
BREACH_LAPSES = timedelta(days=90)
CHECK_IN_STAGES, WINDOW_STAGES = (14, 7, 3, 1, 0), (7, 3, 1)


def check_heartbeats(db: Session, now: datetime | None = None) -> list[dict]:
    """Job: reminders, missed check-ins, closed waiting periods, cancellations. Safe to run at any time, twice, or
    after a long pause. Does nothing while the feature is off: nobody could check in then."""
    if not enabled():
        return []
    from agora.jobs import each_item

    now = aware(now) or utcnow()
    out: list[dict] = []
    ids = db.execute(select(IwvDeposit.id).where(IwvDeposit.state.in_(LIVE)).order_by(IwvDeposit.id)).scalars().all()
    for deposit_id in ids:
        done: list[str] = []
        with each_item(db, f"ifwevanish deposit {deposit_id}"):
            action = tick(db, locked(db, deposit_id), now)
            db.flush()
            done += [action] if action else []
        out += [{"deposit_id": deposit_id, "action": a} for a in done]
    return out


def tick(db: Session, d: IwvDeposit, now: datetime) -> str | None:
    if d.state not in LIVE:
        return None
    _mind_the_clock(d, now)
    _watch_health(db, d)
    held = d.hold_until is not None and now < aware(d.hold_until)  # type: ignore[operator]
    if d.state == "active":
        if d.cancel_at is not None and now >= aware(d.cancel_at) and not held:  # type: ignore[operator]
            return _finish_cancel(db, d)
        return _check_in_due(db, d, now, held)
    if d.state == "release_pending":
        return _window(db, d, now, held)
    return _waiting_for_agents(db, d, now)


def _mind_the_clock(d: IwvDeposit, now: datetime) -> None:
    last = aware(d.last_checked_at or d.created_at)
    if now < last - SKEW:  # type: ignore[operator]
        # The clock went back: whatever was written with the wrong time must neither rush nor block a release.
        if aware(d.last_heartbeat_at) > now:  # type: ignore[operator]
            d.last_heartbeat_at = now
        if d.challenge_until is not None and aware(d.challenge_until) > now + timedelta(days=d.challenge_days):
            d.challenge_until = now + timedelta(days=d.challenge_days)
        d.warned_at, d.notices = None, []
    if now < last - SKEW or now - last > GAP:  # type: ignore[operator]
        d.hold_until = now + HOLD
        d.warned_at, d.notices = None, []
        if d.state == "release_pending" and aware(d.challenge_until) < d.hold_until:  # type: ignore[operator]
            d.challenge_until = d.hold_until
    d.last_checked_at = now


def _watch_health(db: Session, d: IwvDeposit) -> None:
    """Tell the depositor when a release would no longer work: an agent left, was banned or replaced their key."""
    h = people.health(db, d)
    if h["level"] == d.health:
        return
    rank = {"ok": 0, "thin": 1, "broken": 2}
    worse = rank[h["level"]] > rank.get(d.health, 0)
    if worse and h["level"] == "broken":
        why = ("nobody is named to receive it" if "no_recipients" in h["reasons"]
               else f"only {h['agents_ready']} of the {h['agents_needed']} release agents it needs can act")
        if not tell(db, d, people.keeper_ids(db, d, admins_only=True), "Your deposit could not be released right now",
                    f"{d.title}: {why}. Open it to fix this.", kind="ifwevanish.needs_care"):
            return  # try again next time
    elif worse and "agent_unavailable" in h["reasons"]:
        tell(db, d, people.keeper_ids(db, d, admins_only=True), "A release agent of your deposit cannot act",
             f"{d.title}: there is no spare release agent left.", kind="ifwevanish.needs_care")
    d.health = h["level"]


def _remind(db: Session, d: IwvDeposit, now: datetime, due: datetime, stages: list[int], title: str, body: str) -> None:
    """Send the most urgent reminder that is due and not sent yet; the first days go to admins, the last to everyone."""
    passed = [s for s in stages if now >= due - s * DAY]
    fresh = [s for s in passed if str(s) not in (d.notices or [])]
    if not fresh:
        return
    who = people.keeper_ids(db, d, admins_only=d.state == "active" and min(fresh) > 3)
    who = who or people.keeper_ids(db, d)
    if tell(db, d, who, title, body, kind="ifwevanish.check_in") or not who:
        d.notices = [*(d.notices or []), *(str(s) for s in fresh)]
        d.warned_at = d.warned_at or now


def _warned(d: IwvDeposit, now: datetime) -> bool:
    return d.warned_at is not None and now >= aware(d.warned_at) + NOTICE  # type: ignore[operator]


def _check_in_due(db: Session, d: IwvDeposit, now: datetime, held: bool) -> str | None:
    due = aware(d.last_heartbeat_at) + timedelta(days=d.heartbeat_days)  # type: ignore[operator]
    stages = [s for s in CHECK_IN_STAGES if s < d.heartbeat_days]
    _remind(db, d, now, due, stages, "Check in: is your group still here?" if d.group_id else "Check in: are you still here?",
            f"{d.title}: one tap before {day_words(due)} keeps the deposit closed.")
    if now < due or held or not _warned(d, now):
        return None
    ks = people.keepers(db, d)
    if ks and not any(u.status == "active" for u in ks) and any(u.status == "banned" for u in ks):
        return None
    open_trigger(db, d, "missed_heartbeat", None, f"no check-in for {d.heartbeat_days} days", now)
    return "missed_heartbeat"


def _window(db: Session, d: IwvDeposit, now: datetime, held: bool) -> str | None:
    until = aware(d.challenge_until)
    breach = d.trigger.get("kind") == "breach"
    _remind(db, d, now, until, [s for s in WINDOW_STAGES if s < d.challenge_days],  # type: ignore[arg-type]
            "The breach report on your deposit is still open" if breach else f"Last days to say {'your group is' if d.group_id else 'you are'} still here",
            f"{d.title}: the release agents can decide from {day_words(until)}.")
    if now < until or held or not _warned(d, now):  # type: ignore[operator]
        return None
    d.state = "releasable"
    d.trigger = {**d.trigger, "closed_at": now.isoformat()}
    d.warned_at, d.notices = now, []
    record(d, "challenge_window_closed", None)
    _ask_agents(db, d)
    emit(db, d, "releasable")
    return "releasable"


def _ask_agents(db: Session, d: IwvDeposit) -> None:
    waiting = [a.user_id for a in people.agents_of(db, d.id) if a.approved_at is None]
    tell(db, d, waiting, "Your decision is needed: release this deposit?",
         f"{d.title}: the waiting period ended without an answer.", kind="ifwevanish.decide")


def _waiting_for_agents(db: Session, d: IwvDeposit, now: datetime) -> str | None:
    closed = datetime.fromisoformat(d.trigger["closed_at"]) if d.trigger.get("closed_at") else None
    if d.trigger.get("kind") == "breach" and closed and now >= closed + BREACH_LAPSES:
        back_to_active(db, d)
        record(d, "breach_lapsed", None)
        tell(db, d, [*people.keeper_ids(db, d), d.arbiter_id], "The breach report lapsed: the agents did not release")
        return "breach_lapsed"
    if d.warned_at is None or now >= aware(d.warned_at) + AGENTS_AGAIN:  # type: ignore[operator]
        d.warned_at = now
        _ask_agents(db, d)
    return None


def _finish_cancel(db: Session, d: IwvDeposit) -> str:
    named = [a.user_id for a in people.agents_of(db, d.id)] + [b.user_id for b in people.recipients_of(db, d)]
    d.state, d.cancel_at = "cancelled", None
    material.wipe_key(db, d)
    d.ciphertext = None
    record(d, "cancelled", None)
    tell(db, d, [*named, *people.keeper_ids(db, d)], "A sealed deposit was cancelled")
    emit(db, d, "cancelled")
    return "cancelled"
