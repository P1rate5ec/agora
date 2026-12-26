"""Functions other modules may call (If We Vanish)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Text, cast, or_, select
from sqlalchemy.orm import Session

from agora.core.errors import NotFound
from agora.core.ids import utcnow

from . import release, views, watch
from .common import locked, record
from .models import IwvAgent, IwvBeneficiary, IwvDeposit, IwvHandover
from .service import take_off


def deposit_status(db: Session, deposit_id: str) -> dict:
    """No permission check: callers must check the viewer's role."""
    d = db.get(IwvDeposit, deposit_id)
    if d is None:
        raise NotFound("deposit not found")
    return views.to_dict(db, d, None)


def check_heartbeats(db: Session, now: datetime | None = None) -> list[dict]:
    """Job (hourly): reminders, missed check-ins, waiting periods that ended, cancellations. Idempotent (watch.py)."""
    return watch.check_heartbeats(db, now)


def on_switched_on(db: Session, off_since: datetime, now: datetime) -> None:
    """Nobody could check in or object while this was off, and the first notices after a pause are quiet (in the app
    only), which is no fair warning before a release. So the switch counts as a check-in, and a waiting period that was
    running starts again; every later reminder goes out as usual (core/release_resume.py)."""
    for deposit_id in db.scalars(select(IwvDeposit.id).where(IwvDeposit.state.in_(("active", "release_pending")))
                                 .order_by(IwvDeposit.id)).all():
        d = locked(db, deposit_id)
        if d.state == "active":
            d.last_heartbeat_at = now
        elif d.state == "release_pending":
            d.challenge_until = now + timedelta(days=d.challenge_days)
        d.warned_at, d.notices = None, []
    db.flush()


def record_verification(db: Session, deposit_id: str, ok: bool, source: str) -> dict:
    """Referee / Neutral Ground confirms the deposit still runs."""

    d = locked(db, deposit_id)
    if ok:
        d.last_verified_at = utcnow()
    record(d, "verified" if ok else "verification_failed", None, source=source[:64])
    db.flush()
    return views.to_dict(db, d, None)


def export_user_data(db: Session, user_id: str) -> dict:
    """Deposits this person made and the parts they were given in others. No key material: wrapped pieces are only
    ever handed out by the release itself."""
    made = db.execute(select(IwvDeposit).where(IwvDeposit.company_id == user_id)).scalars()
    agent = db.execute(select(IwvAgent, IwvDeposit.title).join(IwvDeposit, IwvDeposit.id == IwvAgent.deposit_id)
                       .where(IwvAgent.user_id == user_id)).all()
    receives = db.execute(select(IwvBeneficiary, IwvDeposit.title)
                          .join(IwvDeposit, IwvDeposit.id == IwvBeneficiary.deposit_id)
                          .where(IwvBeneficiary.user_id == user_id)).all()
    arbiter = db.execute(select(IwvDeposit.id, IwvDeposit.title).where(IwvDeposit.arbiter_id == user_id)).all()
    return {
        "deposits": [{**views.to_dict(db, d, None), "ciphertext_location": d.ciphertext_location,
                      "history": [h for h in d.history or [] if h.get("by") == user_id],
                      "versions": views.versions(db, d)} for d in made],
        "release_agent_for": [{"deposit_id": a.deposit_id, "title": t, "accepted": a.accepted,
                               "approved_at": views.iso(a.approved_at)} for a, t in agent],
        "recipient_of": [{"deposit_id": b.deposit_id, "title": t, "licence_ref": b.licence_ref,
                          "active_until": views.iso(b.active_until), "active": b.active} for b, t in receives],
        "arbiter_of": [{"deposit_id": i, "title": t} for i, t in arbiter]}


def _forget(value: Any, user_id: str) -> Any:
    if isinstance(value, dict):
        return {k: _forget(v, user_id) for k, v in value.items()}
    return "deleted" if value == user_id else value


def delete_user_data(db: Session, user_id: str) -> None:
    """The person's account is gone. Their parts end; the watcher tells the depositor when that leaves too few agents.
    A deleted depositor is not proof of anything by itself: a group's deposit simply stays with the group, and a
    personal one follows its normal clock (no check-in, waiting period, agents decide)."""
    held = select(IwvAgent.deposit_id).where(IwvAgent.user_id == user_id)
    gets = select(IwvBeneficiary.deposit_id).where(IwvBeneficiary.user_id == user_id)
    passed = select(IwvHandover.deposit_id).where(IwvHandover.agent_id == user_id)
    ids = db.execute(select(IwvDeposit.id).where(or_(
        IwvDeposit.company_id == user_id, IwvDeposit.arbiter_id == user_id, IwvDeposit.id.in_(held),
        IwvDeposit.id.in_(gets), IwvDeposit.id.in_(passed), cast(IwvDeposit.history, Text).contains(user_id)))
        .order_by(IwvDeposit.id)).scalars().all()

    for deposit_id in ids:
        d = locked(db, deposit_id)
        release.drop_agent(db, d, user_id)
        release.drop_recipient(db, d, user_id)
        for h in db.execute(select(IwvHandover).where(IwvHandover.deposit_id == d.id,
                                                      IwvHandover.agent_id == user_id)).scalars():
            h.agent_id = f"deleted:{h.id}"[:64]  # a piece already passed on stays with its recipient
        if d.arbiter_id == user_id:
            take_off(db, d, user_id, "arbiter")
        if d.company_id == user_id:
            d.company_id, d.client_ref = "deleted", None
            if d.group_id is None:
                d.title = "[deleted]"
        if (d.owner_envelope or {}).get("by") == user_id:
            d.owner_envelope = None
        d.history = [_forget(h, user_id) for h in d.history or []]
        d.trigger = _forget(d.trigger or {}, user_id)
    db.flush()


