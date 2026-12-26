"""What each side may see of a session. Never: the other side's text, its hash, who of them acted, or when."""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.groups import groups_of

from .erasure import OPEN, expires_at, iso, secrets_of
from .models import RefereeAudit, RefereeSecret, RefereeSession
from .parties import Names, actors, viewing_side

LIST_LIMIT = 100


def waiting_for(s: RefereeSession, submitted: set[str]) -> list[str]:
    if s.status == "proposed":
        return [x for x in ("a", "b") if x not in (s.approvals or {})]
    if s.status == "approved":
        return [x for x in ("a", "b") if x not in submitted]
    return []


def to_dict(db: Session, s: RefereeSession, viewer_side: str | None, user_id: str | None = None,
            names: Names | None = None, secrets: list[RefereeSecret] | None = None) -> dict:
    rows = {x.side: x for x in (secrets_of(db, s) if secrets is None else secrets)}
    names = names or Names(db, [s])
    pending = waiting_for(s, set(rows))
    can_act = False
    if user_id and viewer_side:
        party = (s.a_kind, s.a_id) if viewer_side == "a" else (s.b_kind, s.b_id)
        can_act = user_id in actors(db, *party)
    out = {
        "session_id": s.id, "status": s.status, "origin": s.origin, "origin_ref": s.origin_ref,
        "party_a": names.party(s, "a", viewer_side), "party_b": names.party(s, "b", viewer_side),
        "proposed_by": s.proposed_by, "purpose": s.purpose, "questions": s.questions, "version": s.version,
        "approved_by_sides": sorted((s.approvals or {}).keys()), "secrets_submitted": sorted(rows),
        "answers": s.answers if s.status == "done" else None, "output_valid": s.output_valid,
        "runner": s.runner, "attested": s.attested, "ran_at": iso(s.ran_at), "erased_at": iso(s.erased_at),
        "erasure_seal_id": s.erasure_seal_id, "created_at": iso(s.created_at), "expires_at": iso(expires_at(s)),
        "your_side": viewer_side, "can_act": can_act, "waiting_for": pending,
        "your_turn": bool(can_act and viewer_side in pending),
        "can_edit_questions": bool(can_act and s.status in OPEN and not rows),
        "can_cancel": bool(can_act and s.status in OPEN),
    }
    if viewer_side in rows and (can_act or user_id is None):
        out["my_secret"] = {"sha256": rows[viewer_side].sha256, "seal_id": rows[viewer_side].seal_id}
    return out


def list_for(db: Session, user_id: str) -> list[dict]:
    """The caller's sessions, newest first (at most 100)."""
    ids = {user_id, *(g.id for g in groups_of(db, user_id))}
    sessions = list(db.execute(select(RefereeSession).where(
        or_(RefereeSession.a_id.in_(ids), RefereeSession.b_id.in_(ids)))
        .order_by(RefereeSession.created_at.desc(), RefereeSession.id).limit(LIST_LIMIT)).scalars())
    names = Names(db, sessions)
    secrets: dict[str, list[RefereeSecret]] = {}
    for x in db.execute(select(RefereeSecret).where(RefereeSecret.session_id.in_([s.id for s in sessions]))).scalars():
        secrets.setdefault(x.session_id, []).append(x)
    return [to_dict(db, s, side, user_id, names, secrets.get(s.id, [])) for s in sessions
            if (side := viewing_side(db, s, user_id))]


def audit_view(db: Session, s: RefereeSession, side: str, user_id: str) -> list[dict]:
    """The history with "you", "your_side", "other_side" or "referee" instead of account ids. When the other side
    gave its text is left out: that it did is on the session itself."""
    rows = db.execute(select(RefereeAudit).where(RefereeAudit.session_id == s.id)
                      .order_by(RefereeAudit.created_at, RefereeAudit.id)).scalars().all()
    mine = set(actors(db, s.a_kind, s.a_id) if side == "a" else actors(db, s.b_kind, s.b_id))
    out = []
    for a in rows:
        who = "referee" if a.actor_id == "system" else "you" if a.actor_id == user_id else None
        if who is None:
            theirs = (a.data or {}).get("side") not in (None, side)
            who = "your_side" if a.actor_id in mine and not theirs else "other_side"
        if a.action == "secret_submitted" and (a.data or {}).get("side") != side:
            continue
        out.append({"by": who, "action": a.action, "data": {k: v for k, v in (a.data or {}).items() if k != "side"},
                    "at": iso(a.created_at)})
    return out
