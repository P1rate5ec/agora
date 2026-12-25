"""Neutral Ground sessions: propose, accept, cancel, wipe, expire. Files are in files.py, programs in runs.py,
signatures on results in exports.py, people leaving and data requests in people.py, what members see in views.py."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import get_group, membership
from agora.core.ids import utcnow
from agora.core.notify import notify

from .common import (
    BOTH,
    admin_ids,
    audit,
    aware,
    check_text,
    get_session,
    is_admin,
    is_invited,
    is_open,
    lock_session,
    notify_admins,
    require_human_user,
    room_link,
    seal_record,
    side_of,
    sides,
    sides_of,
)
from .models import ExportRequest, GroundRun, GroundSession, ManifestItem
from .provider import get_provider

log = logging.getLogger("agora.neutralground")
MAX_TTL_DAYS = 30
MAX_META_BYTES = 4000
PROPOSAL_DAYS = 14  # an unanswered proposal is withdrawn after this
MAX_OPEN_PROPOSALS = 5  # unanswered, per proposing group
PROPOSALS_PER_DAY = 10  # per person
WARN_BEFORE = timedelta(hours=24)
WIPEABLE = ("open", "failed", "wiping")
RUN_STUCK_GRACE = timedelta(minutes=15)


def open_session(db: Session, group_a_id: str, group_b_id: str, opened_by: str, purpose: str,
                 meta: dict | None = None, ttl_days: int = MAX_TTL_DAYS, *, invite_user_id: str | None = None,
                 run_approval: bool = True, managed: bool = False) -> GroundSession:
    """Group A's admin proposes. The other side is a group (`group_b_id`) or, when its groups are private, a person the
    opener is connected with (`invite_user_id`), who picks one of their own groups when accepting."""
    if bool(group_b_id) == bool(invite_user_id):
        raise BadRequest("choose the other group, or a person to invite")
    if group_a_id == group_b_id:
        raise BadRequest("two different groups are needed")
    group_a = get_group(db, group_a_id)
    if membership(db, group_a_id, opened_by) is None and not managed:
        raise NotFound("group not found")
    require_human_user(db, opened_by)
    if not is_admin(db, group_a_id, opened_by):
        raise Forbidden("group admins only")
    if group_b_id:
        group_b = get_group(db, group_b_id)
        if membership(db, group_b_id, opened_by) is not None:
            raise BadRequest("the opener must not belong to both groups")
        if group_b.status == "archived":
            raise NotFound("group not found")
    else:
        _check_invitee(db, group_a_id, opened_by, str(invite_user_id))
    if group_a.status == "archived":
        raise Conflict("group is archived")
    if not 1 <= ttl_days <= MAX_TTL_DAYS:
        raise BadRequest(f"ttl_days must be 1..{MAX_TTL_DAYS}")
    if len(json.dumps(meta or {})) > MAX_META_BYTES:
        raise BadRequest("meta is too large")
    check_text(purpose, "purpose")
    if not managed:
        _limit_proposals(db, group_a_id, opened_by)
    s = GroundSession(group_a_id=group_a_id, group_b_id=group_b_id or "", invited_user_id=invite_user_id or None,
                      opened_by=opened_by, purpose=purpose[:2000], meta=meta or {}, accepted_a_by=opened_by,
                      ttl_days=ttl_days, provider=get_provider().name, run_approval=run_approval, managed=managed)
    db.add(s)
    db.flush()
    audit(db, s.id, opened_by, "proposed", {"group_a_id": group_a_id, "group_b_id": group_b_id or None,
                                            "run_approval": run_approval}, group_a_id)
    events.publish(db, "neutralground.proposed", {"session_id": s.id, "group_a_id": group_a_id,
                                                  "group_b_id": group_b_id or None})
    title = "A group proposes a Neutral Ground room"
    if invite_user_id:
        notify(db, invite_user_id, "neutralground.proposed", title, "",
               {"session_id": s.id, **room_link(s.id)})
    else:
        from agora.modules.moderation import api as mod_api

        blocked = {u for u in admin_ids(db, group_b_id) if mod_api.is_blocked(db, opened_by, u)}
        notify_admins(db, [group_b_id], "neutralground.proposed", title, {"session_id": s.id}, skip=blocked)
    return s


def _check_invitee(db: Session, group_a_id: str, opened_by: str, invitee: str) -> None:
    from agora.modules.moderation import api as mod_api
    from agora.modules.requests import api as req_api

    if (invitee == opened_by or not req_api.are_connected(db, opened_by, invitee)
            or mod_api.is_blocked(db, opened_by, invitee) or membership(db, group_a_id, invitee) is not None):
        raise BadRequest("you can invite someone you are connected with who is not in your group")
    require_human_user(db, invitee)


def _limit_proposals(db: Session, group_id: str, user_id: str) -> None:
    from agora.modules.moderation import api as mod_api

    waiting = db.execute(select(func.count()).select_from(GroundSession).where(
        GroundSession.group_a_id == group_id, GroundSession.status == "proposed",
        GroundSession.managed.is_(False))).scalar_one()
    if waiting >= MAX_OPEN_PROPOSALS:
        raise Conflict(f"your group already has {MAX_OPEN_PROPOSALS} proposals waiting for an answer; cancel one first")
    if not mod_api.allow_action(db, user_id, "neutralground.propose", PROPOSALS_PER_DAY, 86_400):
        raise Conflict("you proposed many rooms today; try again tomorrow")


def accept_session(db: Session, session_id: str, user_id: str, group_id: str | None = None) -> GroundSession:
    """The invited side accepts and the room is made. After a failed attempt the same call tries again."""
    s = get_session(db, session_id)
    invited = is_invited(s, user_id)
    if not invited:
        side_of(db, s, user_id)  # 404 for outsiders before anything else
    require_human_user(db, user_id)
    s = lock_session(db, s.id)
    if s.status not in ("proposed", "failed"):
        raise Conflict(f"session is {s.status}")
    side = s.group_b_id or (group_id or "" if invited else "")
    if invited and not side:
        raise BadRequest("choose which of your groups accepts")
    if not side or not is_admin(db, side, user_id):
        raise Forbidden("an admin of the invited group must accept")
    if membership(db, s.group_a_id, user_id) is not None or side == s.group_a_id:
        raise Forbidden(BOTH)
    from agora.modules.moderation import api as mod_api

    if mod_api.is_blocked(db, s.opened_by, user_id):
        raise Conflict("this proposal cannot be accepted")  # never says that someone blocked them
    s.group_b_id, s.accepted_b_by = side, user_id
    audit(db, s.id, user_id, "accepted", group_id=side)
    provider = get_provider()
    try:
        info = provider.provision(s.id, [s.group_a_id, s.group_b_id], s.ttl_days)
    except Exception as exc:  # noqa: BLE001 - provider failures become a state, not a 500
        s.status = "failed"
        audit(db, s.id, "system", "provision_failed", {"error": type(exc).__name__})
        db.flush()
        return s
    now = utcnow()
    s.provider, s.provider_ref, s.attested = provider.name, info["ref"], bool(info.get("attested"))
    s.status, s.opened_at, s.expires_at = "open", now, now + timedelta(days=s.ttl_days)
    audit(db, s.id, "system", "provisioned", {"provider": provider.name, "attested": s.attested})
    db.flush()
    events.publish(db, "neutralground.opened", {"session_id": s.id, "expires_at": s.expires_at.isoformat()})
    notify_admins(db, [s.group_a_id], "neutralground.opened", "Your Neutral Ground room is open", {"session_id": s.id})
    return s


def cancel_session(db: Session, session_id: str, user_id: str) -> GroundSession:
    """Withdraw (group A) or decline (group B, or the invited person) a proposal, or give up after a failed start."""
    s = get_session(db, session_id)
    invited, mine = is_invited(s, user_id), sides_of(db, s, user_id)
    if not mine and not invited:
        raise NotFound("session not found")
    require_human_user(db, user_id)
    if not invited and not any(is_admin(db, g, user_id) for g in mine):
        raise Forbidden("group admins only")
    s = lock_session(db, s.id)
    if s.status not in ("proposed", "failed"):
        raise Conflict(f"session is {s.status}")
    _cancel(db, s, user_id, "cancelled", mine[0] if mine else None)
    others = [g for g in sides(s) if g not in mine]
    notify_admins(db, others, "neutralground.cancelled", "A Neutral Ground proposal was withdrawn or declined",
                  {"session_id": s.id}, skip={user_id})
    return s


def _cancel(db: Session, s: GroundSession, actor_id: str, action: str, group_id: str | None = None) -> None:
    s.status = "cancelled"
    audit(db, s.id, actor_id, action, group_id=group_id)
    db.flush()


# ---- wipe ------------------------------------------------------------------------------------------------------
def _void_pending(db: Session, s: GroundSession) -> None:
    for e in db.execute(select(ExportRequest).where(ExportRequest.session_id == s.id,
                                                    ExportRequest.status == "pending")).scalars():
        e.status = "voided"
    for r in db.execute(select(GroundRun).where(GroundRun.session_id == s.id,
                                                GroundRun.status.in_(("proposed", "queued")))).scalars():
        r.status = "voided"


def _destroy(s: GroundSession) -> dict | None:
    """The provider's evidence, or None when the ground is not confirmed gone."""
    if not s.provider_ref:
        return {}
    provider = get_provider()
    if "fake" in (s.provider, provider.name) and s.provider != provider.name:
        return None  # the server was switched to another kind of room: this one cannot vouch for the old one
    try:
        result = provider.destroy(s.provider_ref)
    except Exception as exc:  # noqa: BLE001 - a room that cannot be destroyed stays closed and is tried again
        log.error("ground destroy failed (%s)", type(exc).__name__)
        return None
    return (result.get("evidence") or {}) if result.get("destroyed") else None


def do_wipe(db: Session, s: GroundSession, actor_id: str, reason: str, group_id: str | None = None) -> GroundSession:
    """Close the room, destroy the ground, seal the record. When the ground cannot be confirmed gone the session stays
    `wiping`: closed for everyone, and the job tries again until it is."""
    if s.status == "wiped":
        return s
    if s.status not in WIPEABLE:
        raise Conflict(f"session is {s.status}")
    reason = s.wipe_reason or reason
    _void_pending(db, s)
    evidence = _destroy(s)
    if evidence is None:
        if s.status != "wiping":
            s.status, s.wipe_reason = "wiping", reason
            audit(db, s.id, actor_id, "wipe_failed", {"reason": reason}, group_id)
        db.flush()
        return s
    now = utcnow()
    n = db.execute(select(func.count()).select_from(ManifestItem).where(ManifestItem.session_id == s.id)).scalar_one()
    record = {"type": "neutralground.wipe/v1", "session_id": s.id, "groups": [s.group_a_id, s.group_b_id],
              "provider": s.provider, "provider_ref": s.provider_ref, "attested": s.attested,
              "reason": reason, "at": now.isoformat(), "items": n, "evidence": evidence}
    s.wipe_seal_id = seal_record(db, actor_id, record, "neutralground.wipe")
    s.status, s.wiped_at, s.wipe_reason = "wiped", now, reason
    audit(db, s.id, actor_id, "wiped", {"reason": reason, "seal_id": s.wipe_seal_id,
                                        "files_deleted": evidence.get("files_deleted")}, group_id)
    db.flush()
    events.publish(db, "neutralground.wiped", {"session_id": s.id, "seal_id": s.wipe_seal_id, "reason": reason})
    notify_admins(db, sides(s), "neutralground.wiped", "A Neutral Ground room was wiped", {"session_id": s.id},
                  skip={actor_id})
    return s


def wipe(db: Session, session_id: str, user_id: str) -> GroundSession:
    """Any human admin of either group, at any time: it also stops a program that is running."""
    s = get_session(db, session_id)
    mine = sides_of(db, s, user_id)
    if not mine:
        raise NotFound("session not found")
    require_human_user(db, user_id)
    if not any(is_admin(db, g, user_id) for g in mine):
        raise Forbidden("group admins only")
    return do_wipe(db, lock_session(db, s.id), user_id, "requested", mine[0])


def close(db: Session, s: GroundSession, reason: str) -> None:
    """End a session from an event handler (a group closed or emptied): the room closes in this transaction and the
    ground is destroyed right after it commits (handlers must not call the network)."""
    from agora.core import sideeffects

    s = lock_session(db, s.id)
    if s.status == "proposed":
        _cancel(db, s, "system", "cancelled")
    elif s.status in ("open", "failed"):
        s.status, s.wipe_reason = "wiping", reason
        _void_pending(db, s)
        db.flush()
        sideeffects.enqueue(db, WIPE_KIND, {"session_id": s.id}, key=f"{WIPE_KIND}:{s.id}")


WIPE_KIND = "neutralground.wipe"


# ---- expiry and upkeep ------------------------------------------------------------------------------------------
def expire_if_due(db: Session, s: GroundSession, now: datetime | None = None) -> bool:
    now = now or utcnow()
    if s.status != "wiping" and (s.status != "open" or is_open(s, now)):
        return False
    s = lock_session(db, s.id)
    if s.status == "wiping" or (s.status == "open" and not is_open(s, now)):
        return do_wipe(db, s, "system", "expired").status == "wiped"
    return False


def expire_due(db: Session, now: datetime | None = None) -> int:
    """Job: wipe rooms past their expiry (and finish wipes that failed), warn a day ahead, withdraw old proposals, end
    runs whose process died. One room's trouble never stops the others."""
    now = now or utcnow()
    n = 0
    due = db.execute(select(GroundSession.id).where(
        (GroundSession.status == "wiping") | ((GroundSession.status == "open") & (GroundSession.expires_at <= now)))
    ).scalars().all()
    for sid in due:
        n += bool(_guarded(db, lambda sid=sid: expire_if_due(db, get_session(db, sid), now)))
    soon = db.execute(select(GroundSession.id).where(
        GroundSession.status == "open", GroundSession.expiry_warned_at.is_(None), GroundSession.expires_at > now,
        GroundSession.expires_at <= now + WARN_BEFORE, GroundSession.ttl_days > 1)).scalars().all()
    for sid in soon:
        _guarded(db, lambda sid=sid: _warn(db, sid, now))
    old = db.execute(select(GroundSession.id).where(
        GroundSession.status == "proposed", GroundSession.created_at <= now - timedelta(days=PROPOSAL_DAYS))
    ).scalars().all()
    for sid in old:
        _guarded(db, lambda sid=sid: _expire_proposal(db, sid))
    for rid in db.execute(select(GroundRun.id).where(GroundRun.status == "running",
                                                     GroundRun.started_at.is_not(None))).scalars().all():
        _guarded(db, lambda rid=rid: _reap(db, rid, now))
    return n


def _guarded(db: Session, fn):
    try:
        with db.begin_nested():
            return fn()
    except Exception as exc:  # noqa: BLE001 - logged and tried again at the next run
        log.error("neutral ground upkeep failed (%s)", type(exc).__name__)
        return None


def _warn(db: Session, session_id: str, now: datetime) -> None:
    s = lock_session(db, session_id)
    s.expiry_warned_at = now
    notify_admins(db, sides(s), "neutralground.expiring", "A Neutral Ground room is wiped within a day",
                  {"session_id": s.id})


def _expire_proposal(db: Session, session_id: str) -> None:
    s = lock_session(db, session_id)
    if s.status == "proposed":
        _cancel(db, s, "system", "proposal_expired")
        notify_admins(db, [s.group_a_id], "neutralground.cancelled", "Your Neutral Ground proposal got no answer",
                      {"session_id": s.id})


def _reap(db: Session, run_id: str, now: datetime) -> None:
    r = db.get(GroundRun, run_id)
    if r is None:
        return
    lock_session(db, r.session_id)
    db.refresh(r)
    limit = timedelta(seconds=r.timeout_s or 3600) + RUN_STUCK_GRACE
    if r.status == "running" and aware(r.started_at) + limit < now:  # type: ignore[operator]
        r.status, r.info = "error", {"note": "interrupted"}
        audit(db, r.session_id, "system", "run", {"run_id": r.id, "status": "error", "note": "interrupted"})
