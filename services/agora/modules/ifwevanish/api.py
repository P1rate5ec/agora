"""Functions other modules may call (If We Vanish)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Text, cast, or_, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow

from . import people, release, views, watch
from .common import locked, record
from .models import IwvAgent, IwvBeneficiary, IwvDeposit, IwvHandover
from .service import take_off

VERIFIERS = ("referee", "neutralground")


def deposit_status(db: Session, deposit_id: str, viewer_id: str) -> dict:
    """What `viewer_id` may see of the deposit; 404 for anyone without a part in it."""
    d = db.get(IwvDeposit, deposit_id)
    if d is None or not people.roles_of(db, d, viewer_id):
        raise NotFound("deposit not found")
    return views.to_dict(db, d, viewer_id)


def check_heartbeats(db: Session, now: datetime | None = None) -> list[dict]:
    """Job (hourly): reminders, missed check-ins, waiting periods that ended, cancellations. Idempotent (watch.py)."""
    return watch.check_heartbeats(db, now)


def record_verification(db: Session, deposit_id: str, ok: bool, source: str, verifier_id: str) -> dict:
    """Referee / Neutral Ground confirms the deposit still runs, for a check that `verifier_id` ran. Only someone the
    deposit already trusts with a decision (a release agent or the arbiter) can put their name under it."""
    if source not in VERIFIERS:
        raise BadRequest("unknown verification source")
    d = locked(db, deposit_id)
    people.require_role(db, d, verifier_id, ("agent", "arbiter"), "only a release agent or the arbiter can verify this deposit")
    if ok:
        d.last_verified_at = utcnow()
    record(d, "verified" if ok else "verification_failed", verifier_id, source=source)
    db.flush()
    return views.to_dict(db, d, verifier_id)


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


