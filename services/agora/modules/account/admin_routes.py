"""Erasure receipts and staff routes for erasure and age-check corrections. router.py adds them with `register`."""
from __future__ import annotations

from datetime import UTC
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.core.models import User
from agora.modules.staffaudit import api as staffaudit

from . import agegate, erasure, remote, service
from .models import AccountErasure, AccountProvisioning

DB = Depends(get_db)
MOD = Depends(staffaudit.staff_human)
ADMIN = Depends(staffaudit.admin_human)
UNFINISHED = ("pending", "failed")


class ResetBody(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def erasure_receipt(erasure_id: str, db: Session = DB) -> dict[str, Any]:
    """The member's deletion receipt. No sign-in (the account is gone): the id is an unguessable token given only in
    the DELETE response, and the answer holds step names and statuses only, no personal data."""
    er = erasure.get(db, erasure_id)
    if er is None:
        raise NotFound("no such erasure")
    return erasure.describe(db, er)


def list_erasures(status: str = "in_progress", limit: int = 100, p: Principal = MOD,
                  db: Session = DB) -> list[dict[str, Any]]:
    q = select(AccountErasure).order_by(AccountErasure.created_at.desc()).limit(max(1, min(limit, 500)))
    if status != "all":
        q = q.where(AccountErasure.status == status)
    return staffaudit.audited(db, p, "account.erasures_view", [erasure.describe(db, er, staff=True) for er in db.scalars(q)],
                              ("account_erasures", None))


def _provisioning_view(row: AccountProvisioning) -> dict[str, Any]:
    """Ids, states and times only: the stored engine message can quote a member's name or address, so staff get
    the error class only."""
    last = row.last_attempt_at
    errors = {(e or "").split(":", 1)[0][:80] for e in (row.zulip_error, row.mastodon_error)} - {""}
    return {"user_id": row.user_id, "chat": row.zulip_status, "feed": row.mastodon_status, "attempts": row.attempts,
            "error": ", ".join(sorted(errors)),
            "last_attempt_at": (last if last.tzinfo else last.replace(tzinfo=UTC)).isoformat() if last else None}


def list_provisioning(limit: int = 100, p: Principal = MOD, db: Session = DB) -> dict[str, Any]:
    """Members whose chat or feed account could not be set up yet (what the retry works through)."""
    unfinished = or_(AccountProvisioning.zulip_status.in_(UNFINISHED), AccountProvisioning.mastodon_status.in_(UNFINISHED))
    rows = db.scalars(select(AccountProvisioning).where(unfinished).order_by(AccountProvisioning.created_at)
                      .limit(max(1, min(limit, 500))))
    out = {"total": db.scalar(select(func.count()).select_from(AccountProvisioning).where(unfinished)) or 0,
           "items": [_provisioning_view(r) for r in rows]}
    return staffaudit.audited(db, p, "account.provisioning_view", out, ("account_provisioning", None))


def retry_all_provisioning(p: Principal = ADMIN, db: Session = DB) -> dict[str, int]:
    staffaudit.record(db, p, "account.provisioning_retry_all", (), ("account_provisioning", None))
    return {"retried": service.retry_failed(db)}


def retry_provisioning(user_id: str, p: Principal = ADMIN, db: Session = DB) -> dict[str, Any]:
    """Set up one member's missing accounts now. Accounts that already exist are kept (idempotent)."""
    user = db.get(User, user_id)
    if user is None or user.status == "deleted":
        raise NotFound("user not found")
    staffaudit.record(db, p, "account.provisioning_retry", [user_id], ("user", user_id))
    row = service.provision_user(db, user_id)
    if row is None:
        raise NotFound("user not found")
    return _provisioning_view(row)


def retry_erasure(erasure_id: str, p: Principal = ADMIN, db: Session = DB) -> dict[str, Any]:
    er = erasure.get(db, erasure_id)
    if er is None:
        raise NotFound("no such erasure")
    erasure.retry(db, er)
    staffaudit.record(db, p, "account.erasure_retry", [er.user_id], ("user", er.user_id))
    return erasure.describe(db, er, staff=True)


def engine_status(user_id: str, p: Principal = MOD, db: Session = DB) -> dict[str, Any]:
    """Whether the chat and feed engines match the account's status (ban, suspend, deactivate, reactivate)."""
    if db.get(User, user_id) is None:
        raise NotFound("user not found")
    staffaudit.record(db, p, "account.engines_view", [user_id], ("user", user_id))
    return remote.status(db, user_id)


def resync_engines(user_id: str, p: Principal = ADMIN, db: Session = DB) -> dict[str, Any]:
    """Manual replay: queue fresh convergence of both engines to the account's current status."""
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("user not found")
    remote.sync(db, user)
    staffaudit.record(db, p, "account.engine_resync", [user_id], ("user", user_id))
    return remote.status(db, user_id)


def reset_age_check(user_id: str, body: ResetBody, p: Principal = MOD, db: Session = DB) -> dict[str, Any]:
    """Staff correction for a genuine typo at the age check (the member contacted support). Clears both flags and any
    refusal marker; the member then enters their date once more. Grants nothing by itself; audited."""
    if user_id == p.user_id:
        raise HTTPException(403, "staff cannot reset their own age check")
    user = db.get(User, user_id)
    if user is None or user.status == "deleted":
        raise NotFound("user not found")
    out = agegate.staff_reset(db, user)
    staffaudit.record(db, p, "account.age_check_reset", [user_id], ("user", user_id), body.reason)
    return out


def register(router: APIRouter) -> None:
    router.add_api_route("/erasures/{erasure_id}", erasure_receipt, methods=["GET"])
    router.add_api_route("/admin/erasures", list_erasures, methods=["GET"])
    router.add_api_route("/admin/erasures/{erasure_id}/retry", retry_erasure, methods=["POST"])
    router.add_api_route("/admin/provisioning", list_provisioning, methods=["GET"])
    router.add_api_route("/admin/provisioning/retry", retry_all_provisioning, methods=["POST"])
    router.add_api_route("/admin/provisioning/{user_id}/retry", retry_provisioning, methods=["POST"])
    router.add_api_route("/admin/users/{user_id}/engines", engine_status, methods=["GET"])
    router.add_api_route("/admin/users/{user_id}/engines/resync", resync_engines, methods=["POST"])
    router.add_api_route("/admin/users/{user_id}/age-check/reset", reset_age_check, methods=["POST"])
