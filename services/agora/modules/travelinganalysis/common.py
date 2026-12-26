"""Shared small helpers: time, audit, locking, who acts for the data-owner group, names."""
from __future__ import annotations

import logging
import os
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User
from agora.core.notify import notify

from .models import AnalysisAudit, AnalysisPackage

log = logging.getLogger("agora.travelinganalysis")
OPEN = ("submitted", "approved", "ran")
DELETED = "deleted"
WAIT_MS = 5000
BUSY = "something is in progress here right now, such as a run; try again in a moment"


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt  # noqa: UP017


def iso(dt: datetime | None) -> str | None:
    return aware(dt).isoformat() if dt else None  # type: ignore[union-attr]


def step_deadline() -> datetime:
    """Every step (review, run, release) has this long; then the package ends and its code is deleted."""
    return utcnow() + timedelta(days=max(1, int(os.environ.get("AGORA_TA_STEP_DAYS", "30"))))


def is_overdue(p: AnalysisPackage) -> bool:
    at = aware(p.expires_at)
    return p.status in OPEN and at is not None and at <= utcnow()


def audit(db: Session, pkg_id: str, actor: str, action: str, data: dict | None = None) -> None:
    db.add(AnalysisAudit(package_id=pkg_id, actor_id=actor, action=action, data=data or {}))
    db.flush()


def require_human_user(db: Session, user_id: str) -> None:
    u = db.get(User, user_id)
    if u is None or u.is_agent:
        raise Forbidden("AI agents cannot do this; a human must approve")


def lock(db: Session, pkg_id: str, wait: bool = False) -> AnalysisPackage:
    """The package row, locked and freshly read. A run holds it for as long as the program works, so others get a
    plain 409 after WAIT_MS instead of hanging; `wait` is for clean-up that must happen (a deleted account)."""
    q = (select(AnalysisPackage).where(AnalysisPackage.id == pkg_id).with_for_update()
         .execution_options(populate_existing=True))
    if wait or db.get_bind().dialect.name != "postgresql":
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = 0"))  # longer than the app's usual limit (core/db.py)
        p = db.execute(q).scalar_one_or_none()
    else:
        try:
            with db.begin_nested():
                db.execute(text(f"SET LOCAL lock_timeout = {int(WAIT_MS)}"))
                p = db.execute(q).scalar_one_or_none()
                db.execute(text("SET LOCAL lock_timeout TO DEFAULT"))
        except OperationalError as exc:
            if getattr(exc.orig, "sqlstate", None) == "55P03":  # lock_not_available
                raise Conflict(BUSY) from exc
            raise
    if p is None:
        raise NotFound("this request was not found")
    return p


def admins(db: Session, group_id: str) -> list[str]:
    return list(db.execute(select(GroupMember.user_id).join(User, User.id == GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.left_at.is_(None), GroupMember.role == "admin",
        User.is_agent.is_(False), User.status == "active").order_by(GroupMember.user_id)).scalars())


def reachable_admins(db: Session, user_id: str, group_id: str) -> list[str]:
    """The group's admins this person may contact; one answer for every reason why there are none."""
    from agora.modules.moderation import api as mod_api

    g = db.get(Group, group_id)
    if g is None or g.status != "open":
        raise NotFound("group not found")
    people = [u for u in admins(db, group_id) if u != user_id and mod_api.may_reach(db, user_id, u)]
    if not people:
        raise Conflict("this group cannot take part right now")
    return people


def tell(db: Session, people: Iterable[str], kind: str, title: str, pkg_id: str, skip: str | None = None) -> None:
    for uid in people:
        if uid not in (skip, DELETED):
            notify(db, uid, kind, title, "", {"package_id": pkg_id})


def is_public(g: Group) -> bool:
    meta = g.meta or {}
    if meta.get("visibility") in ("private", "public"):
        return bool(meta["visibility"] == "public")
    return meta.get("discoverable") is True or meta.get("listed") is True


def clean_text(value: str, limit: int, what: str, required: bool = True) -> str:
    from agora.modules.moderation import api as mod_api

    out = "\n".join(" ".join(line.split()) for line in value.splitlines()).strip()
    if (required and not out) or len(out) > limit or not all(c.isprintable() or c == "\n" for c in out):
        raise BadRequest(f"{what} must be 1 to {limit} ordinary characters")
    if out and not mod_api.check_text(out)[0]:
        raise BadRequest(f"{what} cannot be sent; please reword it")
    return out


def limit_rate(db: Session, user_id: str, action: str, limit: int) -> None:
    from agora.modules.moderation import api as mod_api

    if not mod_api.allow_action(db, user_id, f"travelinganalysis.{action}", limit, 86400):
        raise HTTPException(status_code=429, detail="too many of these today; try again tomorrow")


def refuse_if_paused(db: Session, name: str) -> None:
    """Operator kill switch (tripwire module; missing module = switch off)."""
    try:
        from agora.modules.tripwire import api as tw
    except ImportError:
        return
    if tw.switch_on(db, name):
        raise HTTPException(status_code=503, detail="paused by operator")


def seal(db: Session, fn: str, *args: Any) -> str | None:
    """A time-stamped seal if the seal module runs. Optional: the hashes are on the package either way."""
    try:
        from agora.modules.seal import api as seal_api

        with db.begin_nested():
            return str(getattr(seal_api, fn)(db, *args)["seal_id"])
    except Exception as exc:  # noqa: BLE001 - module off, missing or failing
        log.warning("traveling analysis was not sealed (%s)", type(exc).__name__)
        return None
