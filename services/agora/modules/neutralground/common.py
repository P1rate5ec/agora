"""Shared rules of Neutral Ground: who may act for which side, the session row lock, the audit log, seals, notices."""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import membership
from agora.core.ids import utcnow
from agora.core.models import GroupMember, User
from agora.core.notify import notify

from .models import AuditEntry, GroundSession

HEX64 = re.compile(r"[0-9a-f]{64}")
STEP_KINDS = frozenset(f"neutralground.{k}" for k in ("proposed", "opened", "export_requested", "export_released"))
BOTH = "you belong to both groups, so you cannot decide for either one; ask another admin"


def aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def iso(dt: datetime | None) -> str | None:
    return aware(dt).isoformat() if dt else None  # type: ignore[union-attr]


def audit(db: Session, session_id: str, actor_id: str, action: str, data: dict | None = None,
          group_id: str | None = None) -> None:
    db.add(AuditEntry(session_id=session_id, actor_id=actor_id, action=action, data=data or {}, group_id=group_id))
    db.flush()


# ---- seals (timestamps). The seal module may be missing or switched off: the record then has no seal id.
def seal_hash(db: Session, owner_id: str, sha: str, kind: str, meta: dict) -> str | None:
    from agora.core.release_gate import FeatureUnavailable

    try:
        from agora.modules.seal import api as seal_api

        return seal_api.seal_hash(db, owner_id, sha, kind, meta)["seal_id"]
    except (ImportError, FeatureUnavailable):
        return None


def seal_record(db: Session, owner_id: str, record: dict, kind: str) -> str | None:
    from agora.core.release_gate import FeatureUnavailable

    payload = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    try:
        from agora.modules.seal import api as seal_api

        return seal_api.seal_payload(db, owner_id, payload, kind, meta={"record": record})["seal_id"]
    except (ImportError, FeatureUnavailable):
        return None


def check_text(text: str, what: str) -> None:
    """Free text the other group will read."""
    from agora.modules.moderation import api as mod_api

    if text and not mod_api.check_text(text)[0]:
        raise BadRequest(f"the {what} contains text that is not allowed here")


# ---- who is who
def require_human_user(db: Session, user_id: str) -> None:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("user not found")
    if user.is_agent:
        raise Forbidden("AI agents cannot do this; a human must approve")


def is_admin(db: Session, group_id: str, user_id: str) -> bool:
    m = membership(db, group_id, user_id) if group_id else None
    return m is not None and m.role == "admin"


def sides(s: GroundSession) -> list[str]:
    return [g for g in (s.group_a_id, s.group_b_id) if g]


def sides_of(db: Session, s: GroundSession, user_id: str) -> list[str]:
    return [g for g in sides(s) if membership(db, g, user_id) is not None]


def side_of(db: Session, s: GroundSession, user_id: str) -> str:
    """The group id the user acts for in this session; 404 for outsiders (no existence leak)."""
    mine = sides_of(db, s, user_id)
    if not mine:
        raise NotFound("session not found")
    return mine[0]


def is_invited(s: GroundSession, user_id: str) -> bool:
    """The person a proposal was addressed to, until it is answered."""
    return s.status == "proposed" and bool(user_id) and s.invited_user_id == user_id


def decider_side(db: Session, s: GroundSession, user_id: str) -> str:
    """The side this user may decide for (sign, approve): a human admin of exactly one of the two groups."""
    mine = sides_of(db, s, user_id)
    if not mine:
        raise NotFound("session not found")
    require_human_user(db, user_id)
    admin = [g for g in mine if is_admin(db, g, user_id)]
    if not admin:
        raise Forbidden("group admins only")
    if len(mine) > 1:
        raise Forbidden(BOTH)
    return admin[0]


def add_decision(db: Session, s: GroundSession, given: dict | None, side: str, user_id: str) -> dict:
    """`given` ({group_id: {"user_id", "at"}}) plus this admin's decision. One group decides once, and one person can
    never stand for both groups (not even by changing group in between)."""
    out = dict(given or {})
    if side in out:
        raise Conflict("your group already signed")
    if any(d.get("user_id") == user_id for d in out.values()):
        raise Forbidden("you already signed for the other group; another admin of your group must sign")
    out[side] = {"user_id": user_id, "at": utcnow().isoformat()}
    return out


def standing(db: Session, s: GroundSession, given: dict | None) -> dict:
    """The decisions that still count: the person is still an active human admin of that side and not in the other."""
    out = {}
    for gid, d in (given or {}).items():
        uid = str(d.get("user_id") or "")
        user = db.get(User, uid) if uid else None
        if (gid in sides(s) and user is not None and not user.is_agent and user.status == "active"
                and is_admin(db, gid, uid) and len(sides_of(db, s, uid)) == 1):
            out[gid] = d
    return out


def both_sides(s: GroundSession, given: dict | None) -> bool:
    return len(sides(s)) == 2 and set(sides(s)) <= set(given or {})


# ---- rows
def get_session(db: Session, session_id: str) -> GroundSession:
    s = db.get(GroundSession, session_id)
    if s is None:
        raise NotFound("session not found")
    return s


def lock_session(db: Session, session_id: str) -> GroundSession:
    """The session row, locked until commit (Postgres) and read fresh. Every change of a session, its files, runs or
    signatures goes through this lock, so two admins pressing at once are handled one after the other."""
    db.flush()
    s = db.execute(select(GroundSession).where(GroundSession.id == session_id).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    if s is None:
        raise NotFound("session not found")
    return s


def is_open(s: GroundSession, now: datetime | None = None) -> bool:
    return s.status == "open" and not (s.expires_at and aware(s.expires_at) <= (now or utcnow()))  # type: ignore[operator]


def require_open(s: GroundSession) -> None:
    """Past its expiry a room is closed at once, even before the job has wiped it. (Wiping here would be undone by the
    rollback that follows the refusal, so it is left to the job and to `GET`.)"""
    if not is_open(s):
        raise Conflict("this room has expired" if s.status == "open" else f"session is {s.status}")


# ---- notices
def admin_ids(db: Session, group_id: str) -> list[str]:
    if not group_id:
        return []
    return list(db.execute(select(GroupMember.user_id).join(User, User.id == GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.left_at.is_(None), GroupMember.role == "admin",
        User.is_agent.is_(False), User.status == "active")).scalars())


def room_link(session_id: str) -> dict:
    return {"link": f"/neutral-ground?room={session_id}"}


def notify_admins(db: Session, group_ids: list[str], kind: str, title: str, data: dict,
                  skip: set[str] | None = None) -> None:
    """No names in the text: a notification may show on a locked phone. The module that opened a managed room tells its
    members about each step itself, with a link to where they can act."""
    room = db.get(GroundSession, data["session_id"])
    if room is not None and room.managed and kind in STEP_KINDS:
        return
    data = {**data, **room_link(data["session_id"])}
    for uid in sorted({u for g in group_ids for u in admin_ids(db, g)} - (skip or set())):
        notify(db, uid, kind, title, "", data)
