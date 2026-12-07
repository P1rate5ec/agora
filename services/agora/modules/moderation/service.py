"""Moderation logic: blocks, reports, enforcement, appeals, rate limiting, data export."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.orm import Session

from agora.core import events, sideeffects
from agora.core.bridge import get_chat_bridge, get_social_bridge
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import reports, safety
from .models import Appeal, AuditLog, Block, ModAction, RateEvent, Report

log = logging.getLogger("agora.moderation")

TARGET_KINDS = ("user", "chat_message", "feed_status", "profile", "group", "agent", "other")
REASONS = ("spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other")
RESOLUTIONS = ("dismiss", "warn", "remove_content", "suspend", "ban")
_USER_KINDS = ("user", "profile", "agent")


def audit(db: Session, actor_id: str, action: str, subject_type: str, subject_id: str, detail: dict | None = None) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, subject_type=subject_type, subject_id=subject_id, detail=detail or {}))


# ---------------------------------------------------------------- blocks
def is_blocked(db: Session, a: str, b: str) -> bool:
    return db.execute(
        select(Block.id).where(
            or_((Block.blocker_id == a) & (Block.blocked_id == b), (Block.blocker_id == b) & (Block.blocked_id == a))
        ).limit(1)
    ).first() is not None


def blocked_ids(db: Session, user_id: str) -> set[str]:
    rows = db.execute(select(Block.blocker_id, Block.blocked_id).where(or_(Block.blocker_id == user_id, Block.blocked_id == user_id))).all()
    return {b if a == user_id else a for a, b in rows}


def blocked_by(db: Session, user_id: str) -> set[str]:
    return set(db.execute(select(Block.blocker_id).where(Block.blocked_id == user_id)).scalars())


def blocks_by(db: Session, user_id: str) -> list[Block]:
    return list(db.execute(select(Block).where(Block.blocker_id == user_id).order_by(Block.created_at)).scalars())


def block(db: Session, blocker_id: str, blocked_id: str) -> Block:
    if blocker_id == blocked_id:
        raise BadRequest("you cannot block yourself")
    target = db.get(User, blocked_id)
    me = db.get(User, blocker_id)
    if target is None or me is None:
        raise NotFound("user not found")
    row = db.execute(select(Block).where(Block.blocker_id == blocker_id, Block.blocked_id == blocked_id)).scalar_one_or_none()
    if row is None:
        row = Block(blocker_id=blocker_id, blocked_id=blocked_id)
        db.add(row)
        db.flush()
        _enqueue_engine_block(db, blocker_id, blocked_id)
        audit(db, blocker_id, "block", "user", blocked_id)
        events.publish(db, "moderation.blocked", {"blocker_id": blocker_id, "blocked_id": blocked_id})
    return row


def unblock(db: Session, blocker_id: str, blocked_id: str) -> bool:
    row = db.execute(select(Block).where(Block.blocker_id == blocker_id, Block.blocked_id == blocked_id)).scalar_one_or_none()
    if row is None:
        return False
    db.delete(row)
    db.flush()
    _enqueue_engine_block(db, blocker_id, blocked_id)  # the chat handler keeps the chat mute while a personal mute stands
    audit(db, blocker_id, "unblock", "user", blocked_id)
    events.publish(db, "moderation.unblocked", {"blocker_id": blocker_id, "blocked_id": blocked_id})
    return True


CHAT_BLOCK, FEED_BLOCK = "moderation.chat_block", "moderation.feed_block"


def _enqueue_engine_block(db: Session, blocker_id: str, blocked_id: str) -> None:
    """Queue the engine side of a block or unblock (outbox: runs after commit, retried by the worker).

    The handlers (moderation/handlers.py) are state-based: they read whether the block exists when they run and set
    the engines to match, so they are idempotent and a late retry can never re-apply a block that was lifted."""
    for kind in (CHAT_BLOCK, FEED_BLOCK):
        sideeffects.enqueue(db, kind, {"blocker_id": blocker_id, "blocked_id": blocked_id},
                            key=engine_block_key(kind, blocker_id, blocked_id))


def engine_block_key(kind: str, blocker_id: str, blocked_id: str) -> str:
    return f"{kind}:{blocker_id}:{blocked_id}"


def _block_row(db: Session, blocker_id: str, blocked_id: str) -> Block | None:
    return db.execute(select(Block).where(Block.blocker_id == blocker_id, Block.blocked_id == blocked_id)).scalar_one_or_none()


def apply_chat_block(db: Session, blocker_id: str, blocked_id: str) -> None:
    """Outbox handler body. Zulip has no per-pair block, so the strongest engine control is the blocker's mute of the
    other person (Agora also refuses DMs, requests and calls between them). Raises on engine failure (retried)."""
    me, target = db.get(User, blocker_id), db.get(User, blocked_id)
    if not (me and target and me.zulip_user_id and target.zulip_user_id):
        return
    if _block_row(db, blocker_id, blocked_id) is not None:
        get_chat_bridge().set_muted(me.zulip_user_id, target.zulip_user_id, True)
    elif not safety.is_muted(db, blocker_id, blocked_id):  # a personal mute keeps the chat mute
        get_chat_bridge().set_muted(me.zulip_user_id, target.zulip_user_id, False)


def apply_feed_block(db: Session, blocker_id: str, blocked_id: str) -> None:
    """Outbox handler body: Mastodon block / unblock to match Agora. Raises on engine failure (retried)."""
    me, target = db.get(User, blocker_id), db.get(User, blocked_id)
    if not (me and target and me.mastodon_account_id and target.mastodon_account_id):
        return
    social = get_social_bridge()
    if _block_row(db, blocker_id, blocked_id) is not None:
        social.block(me.mastodon_account_id, target.mastodon_account_id)
    elif hasattr(social, "unblock"):
        social.unblock(me.mastodon_account_id, target.mastodon_account_id)


def reconcile_engine_blocks(db: Session) -> dict[str, int]:
    """Nightly: queue fixes where the chat or feed engine disagrees with Agora's blocks (reconcile module job).

    Where the bridge can list a member's engine state (`list_muted` on chat, `list_blocks` on the feed) the job
    compares and queues the missing ones, plus engine blocks Agora no longer has (the state-based handlers then lift
    them). Where it cannot, it re-queues every block whose last engine call never completed (dead, or no done row
    since the block was made), which covers failed and pre-outbox blocks. Network reads only; fixes go to the outbox."""
    out = {"checks": 0, "queued": 0, "errors": 0}
    blocks = list(db.execute(select(Block).order_by(Block.blocker_id)).scalars())
    by_blocker: dict[str, list[Block]] = {}
    for b in blocks:
        by_blocker.setdefault(b.blocker_id, []).append(b)
    chat, social = get_chat_bridge(), get_social_bridge()
    specs = ((CHAT_BLOCK, getattr(chat, "list_muted", None), "zulip_user_id"),
             (FEED_BLOCK, getattr(social, "list_blocks", None), "mastodon_account_id"))
    for kind, lister, attr in specs:
        for blocker_id, rows in by_blocker.items():
            out["checks"] += len(rows)
            me = db.get(User, blocker_id)
            if me is None or not getattr(me, attr):
                continue
            try:
                todo = (_diff_listed(db, me, rows, lister, attr) if lister is not None
                        else [r.blocked_id for r in rows if not _engine_done(db, kind, r)])
            except Exception:  # noqa: BLE001 - one member's engine read failing must not stop the run
                log.warning("block reconcile read failed for one member (%s)", kind)
                out["errors"] += 1
                continue
            for blocked_id in todo:
                if sideeffects.enqueue(db, kind, {"blocker_id": blocker_id, "blocked_id": blocked_id},
                                       key=engine_block_key(kind, blocker_id, blocked_id)):
                    out["queued"] += 1
    db.flush()
    return out


def _diff_listed(db: Session, me: User, rows: list[Block], lister: Any, attr: str) -> list[str]:
    engine = {str(x) for x in (lister(getattr(me, attr)) or [])}
    targets = {r.blocked_id: db.get(User, r.blocked_id) for r in rows}
    missing = [uid for uid, u in targets.items() if u is not None and getattr(u, attr) and str(getattr(u, attr)) not in engine]
    wanted = {str(getattr(u, attr)) for u in targets.values() if u is not None and getattr(u, attr)}
    stray = engine - wanted
    if attr == "zulip_user_id":  # chat: a personal mute legitimately mutes too
        muted = {str(getattr(u, attr)) for u in (db.get(User, m) for m in safety.muted_ids(db, me.id)) if u is not None}
        stray -= muted
    extra = list(db.execute(select(User.id).where(getattr(User, attr).in_(stray))).scalars()) if stray else []
    return missing + extra


def _engine_done(db: Session, kind: str, row: Block) -> bool:
    key = engine_block_key(kind, row.blocker_id, row.blocked_id)
    q = select(sideeffects.SideEffect.id).where(sideeffects.SideEffect.key == key,
                                                sideeffects.SideEffect.status.in_(("done", "pending")))
    if row.created_at is not None:
        q = q.where(sideeffects.SideEffect.created_at >= row.created_at)
    return db.execute(q.limit(1)).first() is not None


# ---------------------------------------------------------------- reports
def create_report(
    db: Session, reporter_id: str | None, kind: str, target_id: str, reason: str, details: str = "",
    evidence_ids: list[str] | None = None, target_user_id: str | None = None, source: str = "user",
) -> Report:
    if kind not in TARGET_KINDS:
        raise BadRequest(f"target kind must be one of {', '.join(TARGET_KINDS)}")
    if reason not in REASONS:
        raise BadRequest(f"reason must be one of {', '.join(REASONS)}")
    claimed = None
    if reporter_id is not None:  # a member's report: the target comes from the reported object (audit N11)
        claimed = target_user_id if target_user_id and target_user_id != target_id else None
        target_user_id = reports.bind_target(db, kind, target_id)
    elif kind in _USER_KINDS:
        target_user_id = target_user_id or target_id
    if reporter_id and target_user_id == reporter_id:
        raise BadRequest("you cannot report yourself")
    rep = Report(
        reporter_id=reporter_id, source=source, target_kind=kind, target_id=target_id, target_user_id=target_user_id,
        claimed_user_id=claimed,
        reason=reason, details=details[:2000], evidence_ids=list(evidence_ids or [])[:10],
    )
    db.add(rep)
    db.flush()
    events.publish(db, "moderation.report_created", {"report_id": rep.id, "kind": kind, "source": source})
    return rep


def auto_flag(db: Session, kind: str, target_id: str, user_id: str | None, reasons: list[str]) -> Report | None:
    """Queue content that failed the filter (one open item per target). Stores reason codes, never the text."""
    serialize(db, f"moderation.auto_flag:{kind}:{target_id}")
    dup = db.execute(select(Report.id).where(Report.target_kind == kind, Report.target_id == target_id, Report.source == "auto")).first()
    if dup:
        return None
    return create_report(db, None, kind, target_id, "spam" if any(r.startswith("spam") for r in reasons) else "other",
                         "auto-flagged: " + ", ".join(reasons), target_user_id=user_id, source="auto")


def queue(db: Session, status: str | None = "open", limit: int = 50, offset: int = 0) -> list[Report]:
    stmt = select(Report).order_by(Report.created_at).limit(min(limit, 200)).offset(offset)
    if status == "pending":  # open, assigned and awaiting a second moderator
        stmt = stmt.where(Report.status != "resolved")
    elif status == "open":  # needs action: new reports and bans waiting for a second moderator (audit N11)
        stmt = stmt.where(Report.status.in_(("open", reports.AWAITING)))
    elif status:
        stmt = stmt.where(Report.status == status)
    return list(db.execute(stmt).scalars())


def _report(db: Session, report_id: str) -> Report:
    rep = db.get(Report, report_id)
    if rep is None:
        raise NotFound("report not found")
    return rep


def assign(db: Session, report_id: str, moderator_id: str) -> Report:
    rep = _report(db, report_id)
    if rep.status == "resolved":
        raise Conflict("already resolved")
    rep.status, rep.assigned_to = ("assigned" if rep.status != reports.AWAITING else rep.status), moderator_id
    audit(db, moderator_id, "report.assign", "report", rep.id)
    return rep


def resolve(db: Session, report_id: str, moderator_id: str, action: str, note: str = "", actor_is_admin: bool = False,
            target_user_id: str | None = None) -> Report:
    """Rules in reports.py (audit N11): server-bound targets, no acting on your own report, two-person bans."""
    if action not in RESOLUTIONS:
        raise BadRequest(f"action must be one of {', '.join(RESOLUTIONS)}")
    serialize(db, f"moderation.resolve:{report_id}")
    rep = _report(db, report_id)
    db.refresh(rep)
    return reports.resolve(db, rep, moderator_id, action, note, actor_is_admin, target_user_id)


def apply_resolution(db: Session, rep: Report, moderator_id: str, action: str, note: str = "") -> Report:
    rep.status, rep.resolution, rep.resolution_note = "resolved", action, note[:2000]
    rep.resolved_by, rep.resolved_at = moderator_id, utcnow()
    audit(db, moderator_id, f"report.resolve.{action}", "report", rep.id,
          {"target_user_id": rep.target_user_id, "proposed_by": rep.proposed_by})
    if action != "dismiss" and rep.target_user_id:
        act = ModAction(user_id=rep.target_user_id, kind=action, report_id=rep.id, reason=note[:2000], actor_id=moderator_id)
        db.add(act)
        db.flush()
        if action == "warn":
            notify(db, act.user_id, "moderation.warning", "A moderator sent you a warning",
                   "Please review the community rules. You may appeal this action.", {"action_id": act.id})
        elif action == "remove_content":
            events.publish(db, "moderation.content_removed", {"kind": rep.target_kind, "target_id": rep.target_id, "user_id": act.user_id})
            notify(db, act.user_id, "moderation.removed", "Your content was removed",
                   "It broke the community rules. You may appeal this action.", {"action_id": act.id})
        else:
            _enforce(db, act.user_id, action, act, moderator_id)
    return rep


def _enforce(db: Session, user_id: str, kind: str, act: ModAction, actor_id: str) -> None:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("user not found")
    user.status = "banned"  # suspend and ban both stop sign-in (auth rejects banned); the action row keeps the difference
    # Engine side after commit, retried (outbox). The handlers re-check that the account is still banned.
    sideeffects.enqueue(db, CHAT_DEACTIVATE, {"user_id": user_id}, key=f"{CHAT_DEACTIVATE}:{user_id}")
    sideeffects.enqueue(db, FEED_SUSPEND, {"user_id": user_id}, key=f"{FEED_SUSPEND}:{user_id}")
    events.publish(db, "user.banned", {"user_id": user_id, "kind": kind, "action_id": act.id, "by": actor_id})
    notify(db, user_id, "moderation.suspended", "Your account was restricted", "You may appeal this decision.", {"action_id": act.id})


CHAT_DEACTIVATE, FEED_SUSPEND = "moderation.chat_deactivate", "moderation.feed_suspend"


def apply_chat_deactivate(db: Session, user_id: str) -> None:
    user = db.get(User, user_id)
    if user is not None and user.status == "banned" and user.zulip_user_id:
        get_chat_bridge().deactivate_user(user.zulip_user_id)


def apply_feed_suspend(db: Session, user_id: str) -> None:
    user = db.get(User, user_id)
    if user is not None and user.status == "banned" and user.mastodon_account_id:
        get_social_bridge().suspend_account(user.mastodon_account_id)


def ban_user(db: Session, user_id: str, actor_id: str, kind: str = "ban", reason: str = "") -> ModAction:
    """Direct enforcement without a report (admin tooling)."""
    if kind not in ("suspend", "ban"):
        raise BadRequest("kind must be suspend or ban")
    act = ModAction(user_id=user_id, kind=kind, reason=reason[:2000], actor_id=actor_id)
    db.add(act)
    db.flush()
    _enforce(db, user_id, kind, act, actor_id)
    audit(db, actor_id, f"user.{kind}", "user", user_id)
    return act


def unban_user(db: Session, user_id: str, actor_id: str) -> None:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("user not found")
    if user.status != "banned":
        raise Conflict("user is not suspended or banned")
    user.status = "active"
    now = utcnow()
    for act in db.execute(select(ModAction).where(ModAction.user_id == user_id, ModAction.active.is_(True), ModAction.kind.in_(("suspend", "ban")))).scalars():
        act.active, act.lifted_at = False, now
    audit(db, actor_id, "user.unban", "user", user_id)
    events.publish(db, "user.unbanned", {"user_id": user_id, "by": actor_id})
    notify(db, user_id, "moderation.restored", "Your account was restored")


# ---------------------------------------------------------------- appeals
def actions_for(db: Session, user_id: str) -> list[ModAction]:
    return list(db.execute(select(ModAction).where(ModAction.user_id == user_id).order_by(ModAction.created_at.desc())).scalars())


def file_appeal(db: Session, user_id: str, action_id: str, text: str) -> Appeal:
    act = db.get(ModAction, action_id)
    if act is None or act.user_id != user_id:
        raise NotFound("action not found")
    if db.execute(select(Appeal.id).where(Appeal.action_id == action_id)).first():
        raise Conflict("this action was already appealed")
    ap = Appeal(action_id=action_id, user_id=user_id, text=text[:4000])
    db.add(ap)
    db.flush()
    audit(db, user_id, "appeal.file", "action", action_id)
    return ap


def decide_appeal(db: Session, appeal_id: str, moderator_id: str, overturn: bool, note: str = "") -> Appeal:
    ap = db.get(Appeal, appeal_id)
    if ap is None:
        raise NotFound("appeal not found")
    if ap.status != "open":
        raise Conflict("appeal already decided")
    act = db.get(ModAction, ap.action_id)
    if act and act.user_id == moderator_id:
        raise Forbidden("you cannot decide your own appeal")
    proposer = db.get(Report, act.report_id).proposed_by if act and act.report_id and db.get(Report, act.report_id) else None
    if act and moderator_id in (act.actor_id, proposer):
        raise Forbidden("another moderator must decide an appeal against your own action")
    ap.status, ap.decided_by, ap.decision_note = ("overturned" if overturn else "upheld"), moderator_id, note[:2000]
    audit(db, moderator_id, f"appeal.{ap.status}", "appeal", ap.id)
    if overturn and act:
        user = db.get(User, act.user_id)
        if act.kind in ("suspend", "ban") and act.active and user and user.status == "banned":
            unban_user(db, act.user_id, moderator_id)
        act.active = False
    notify(db, ap.user_id, "moderation.appeal", f"Your appeal was {ap.status}", note[:500], {"appeal_id": ap.id})
    return ap


def open_appeals(db: Session) -> list[Appeal]:
    return list(db.execute(select(Appeal).where(Appeal.status == "open").order_by(Appeal.created_at)).scalars())


def audit_log(db: Session, limit: int = 100, offset: int = 0) -> list[AuditLog]:
    return list(db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500)).offset(offset)).scalars())


# ---------------------------------------------------------------- rate limiting
def serialize(db: Session, key: str) -> None:
    """Serialize a check-then-insert on `key` until the caller's transaction ends (audit M2). Postgres: a
    transaction-scoped advisory lock, shared by every app process on the database. SQLite serializes writers."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})


def allow_action(db: Session, user_id: str, action: str, limit: int, per_seconds: int) -> bool:
    """Sliding window: allow (and record) if fewer than `limit` of `action` happened in the last `per_seconds`.
    The count and the insert run under a per-(user, action) lock, so parallel requests cannot exceed `limit`."""
    serialize(db, f"moderation.rate:{user_id}:{action}")
    now = utcnow()
    cutoff = now - timedelta(seconds=per_seconds)
    db.execute(delete(RateEvent).where(RateEvent.created_at < now - timedelta(days=1), RateEvent.action == action))
    used = db.execute(
        select(func.count()).select_from(RateEvent).where(RateEvent.user_id == user_id, RateEvent.action == action, RateEvent.created_at >= cutoff)
    ).scalar_one()
    if used >= limit:
        return False
    db.add(RateEvent(user_id=user_id, action=action, created_at=now))
    db.flush()
    return True


# ---------------------------------------------------------------- data lifecycle
def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    def d(r: Any, *cols: str) -> dict[str, Any]:
        return {c: (v.isoformat() if hasattr(v, "isoformat") else v) for c in cols for v in [getattr(r, c)]}

    blocks = db.execute(select(Block).where(Block.blocker_id == user_id)).scalars()
    reports = db.execute(select(Report).where(Report.reporter_id == user_id)).scalars()
    appeals = db.execute(select(Appeal).where(Appeal.user_id == user_id)).scalars()
    return {
        "blocks": [d(b, "blocked_id", "created_at") for b in blocks],
        "reports_filed": [d(r, "id", "target_kind", "target_id", "reason", "details", "status", "created_at") for r in reports],
        "actions_against_me": [d(a, "id", "kind", "reason", "active", "created_at") for a in actions_for(db, user_id)],
        "appeals": [d(a, "id", "action_id", "text", "status", "created_at") for a in appeals],
        "safety": safety.export_user_data(db, user_id),
    }


def erase_user(db: Session, user_id: str) -> None:
    """On user.deleted: drop blocks and rate events, detach the reporter from reports. Reports about the user, actions and
    the audit log are kept (safety and legal record) but hold no profile data."""
    db.execute(delete(Block).where(or_(Block.blocker_id == user_id, Block.blocked_id == user_id)))
    db.execute(delete(RateEvent).where(RateEvent.user_id == user_id))
    for r in db.execute(select(Report).where(Report.reporter_id == user_id)).scalars():
        r.reporter_id, r.details = None, ""
    for a in db.execute(select(Appeal).where(Appeal.user_id == user_id)).scalars():
        a.text = ""
    safety.erase_user(db, user_id)
