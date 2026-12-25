"""Blocks, bans, deactivation and deletion end live sessions and stop pings. Every join also re-checks (session.py),
so nothing depends on these handlers having run."""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.notify import notify

from .models import HelpRequest, Ping
from .registry import get_helper
from .state import OPEN_STATES, close_pings, transition, withdraw

_END = {"state": "cancelled", "next_wave_at": None, "room_name": None}


def _drop_ping(db: Session, ping: Ping) -> None:
    ping.status = "closed"
    withdraw(db, ping.helper_id, ping.request_id)


def end_between(db: Session, a: str, b: str) -> None:
    """One of the two blocked the other: end their session and take back pings between them. Nobody is told why."""
    pair = (a, b)
    rows = db.execute(select(HelpRequest).where(HelpRequest.requester_id.in_(pair), HelpRequest.helper_id.in_(pair),
                                                HelpRequest.state == "matched")).scalars().all()
    for req in rows:
        transition(db, req, {"state": "matched", "helper_id": req.helper_id}, _END)
    pings = db.execute(select(Ping).join(HelpRequest, HelpRequest.id == Ping.request_id).where(
        Ping.helper_id.in_(pair), HelpRequest.requester_id.in_(pair), Ping.status == "pinged")).scalars().all()
    for p in pings:
        _drop_ping(db, p)
    db.flush()


def stop_user(db: Session, user_id: str) -> None:
    """The account may no longer take part (banned, deactivated, leaving, held): end what is open."""
    h = get_helper(db, user_id)
    if h:
        h.on_call_until = None
    rows = db.execute(select(HelpRequest).where(
        or_(HelpRequest.requester_id == user_id, HelpRequest.helper_id == user_id),
        HelpRequest.state.in_(OPEN_STATES))).scalars().all()
    for req in rows:
        mine = req.requester_id == user_id
        if not mine and req.state != "matched":
            continue
        other = req.helper_id if mine else req.requester_id
        if not transition(db, req, {"state": req.state}, _END):
            continue
        close_pings(db, req)
        if other:
            notify(db, other, "overmyshoulder.cancelled", "Help session ended", "This help session is closed.",
                   {"request_id": req.id})
    for p in db.execute(select(Ping).where(Ping.helper_id == user_id, Ping.status == "pinged")).scalars():
        _drop_ping(db, p)
    db.flush()
