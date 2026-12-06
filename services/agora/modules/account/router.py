from __future__ import annotations

import hmac
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.auth import (
    Principal,
    first_seen_user,
    get_principal,
    require_admin,
    require_human,
    require_moderator,
)
from agora.core.config import get_settings
from agora.core.db import get_db
from agora.core.errors import BadRequest, NotFound
from agora.core.models import User
from agora.modules.staffaudit import api as staffaudit

from . import feedlink, service

router = APIRouter(prefix="/account", tags=["account"])
DB = Depends(get_db)
PRINCIPAL = Depends(get_principal)
HUMAN = Depends(require_human)
MOD = Depends(require_moderator)
ADMIN = Depends(require_admin)


class ConfirmAdult(BaseModel):
    confirm: bool


class BanBody(BaseModel):
    reason: str = ""


def _check_secret(x_agora_secret: str | None, authorization: str | None) -> None:
    given = x_agora_secret or (authorization or "").removeprefix("Bearer ").strip()
    if not given or not hmac.compare_digest(given, get_settings().internal_webhook_secret):
        raise HTTPException(401, "bad secret")


@router.post("/keycloak/events")
def keycloak_events(body: dict[str, Any], db: Session = DB, x_agora_secret: str | None = Header(default=None),
                    authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """Keycloak event listener webhook. Handles user events (REGISTER, DELETE_ACCOUNT) and admin events (USER DELETE)."""
    _check_secret(x_agora_secret, authorization)
    etype = str(body.get("type", "")).upper()
    details = body.get("details") or {}
    sub = body.get("userId")
    if not sub and body.get("resourceType") == "USER":  # admin event: resourcePath "users/<id>"
        sub = str(body.get("resourcePath", "")).removeprefix("users/") or None
        etype = "DELETE_ACCOUNT" if str(body.get("operationType", "")).upper() == "DELETE" else etype
    if not sub:
        raise BadRequest("userId missing")
    user = db.execute(select(User).where(User.keycloak_sub == sub)).scalar_one_or_none()
    if etype == "REGISTER":
        if user is None:
            # The member's first API calls can race this webhook: first_seen_user re-reads the winner's row
            # instead of failing on the unique keycloak_sub (review 736d350 #1).
            user = first_seen_user(db, {"sub": sub, "email": details.get("email"),
                                        "preferred_username": details.get("username") or details.get("first_name") or ""})
        else:
            service.provision_user(db, user.id)  # idempotent
        return {"ok": True, "user_id": user.id}
    if etype in ("DELETE_ACCOUNT", "DELETE"):
        deleted = bool(user and service.delete_account(db, user.id))
        return {"ok": True, "deleted": deleted}
    return {"ok": True, "ignored": etype}


@router.get("/me")
def me(p: Principal = PRINCIPAL, db: Session = DB) -> dict[str, Any]:
    user = db.get(User, p.user_id)
    if user is None:
        raise NotFound()
    prov = service.get_provisioning(db, user.id)
    out = service.user_summary(user)
    out["provisioning"] = {"zulip": prov.zulip_status, "mastodon": prov.mastodon_status}
    return out


class ConfirmAge(BaseModel):
    birth_date: date  # used once to work out the two flags below, then dropped: never stored or logged


MIN_AGE, ADULT_AGE = 13, 18  # decided by the founder 2026-12-06 (under 13 needs parental consent; paid features 18+)


def _age_on(birth: date, today: date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def _mark_checked(db: Session, user: User, adult: bool) -> None:
    changed = False
    if not user.age_checked:
        user.age_checked, changed = True, True
    if adult and not user.adult_confirmed:
        user.adult_confirmed, changed = True, True
    if user.status == "pending":
        user.status, changed = "active", True
    if changed:
        db.flush()
        events.publish(db, "user.age_checked", {"user_id": user.id, "adult": user.adult_confirmed})


@router.post("/confirm-age")
def confirm_age(body: ConfirmAge, p: Principal = HUMAN, db: Session = DB) -> dict[str, Any]:
    """One-time age check at sign-up. Only the outcome is kept (age_checked, adult_confirmed), never the date.
    Under 13: refused with a neutral message and nothing is recorded."""
    user = db.get(User, p.user_id)
    if user is None:
        raise NotFound()
    today = datetime.now(UTC).date()
    if body.birth_date > today or body.birth_date.year < today.year - 120:
        raise BadRequest("enter a real date of birth")
    age = _age_on(body.birth_date, today)
    if age < MIN_AGE:
        raise HTTPException(status_code=403, detail="We can't create an Agora account for you right now.")
    _mark_checked(db, user, adult=age >= ADULT_AGE)
    return {"age_checked": True, "adult_confirmed": user.adult_confirmed}


@router.post("/confirm-adult")
def confirm_adult(body: ConfirmAdult, p: Principal = HUMAN, db: Session = DB) -> dict[str, Any]:
    """Older clients: a self-declared "18 or older". Prefer /confirm-age."""
    if not body.confirm:
        raise BadRequest("confirm is required")
    user = db.get(User, p.user_id)
    if user is None:
        raise NotFound()
    _mark_checked(db, user, adult=True)
    return {"adult_confirmed": True, "age_checked": True}


@router.post("/export")
def export(p: Principal = HUMAN, db: Session = DB) -> dict[str, Any]:
    return service.collect_export(db, p.user_id)


@router.delete("/me")
def delete_me(p: Principal = HUMAN, db: Session = DB) -> dict[str, Any]:
    return {"deleted": service.delete_account(db, p.user_id)}


@router.post("/admin/users/{user_id}/ban")
def ban_user(user_id: str, body: BanBody, p: Principal = MOD, db: Session = DB) -> dict[str, Any]:
    if user_id == p.user_id:
        raise BadRequest("cannot ban yourself")
    target = db.get(User, user_id)
    if target is not None and target.is_admin and not p.is_admin:
        raise HTTPException(403, "only an admin can ban an admin")
    if service.ban(db, user_id, body.reason, p.user_id) is None:
        raise NotFound("user not found")
    staffaudit.record(db, p, "account.ban", [user_id], ("user", user_id), body.reason)
    return {"user_id": user_id, "status": "banned"}


@router.post("/admin/users/{user_id}/unban")
def unban_user(user_id: str, p: Principal = MOD, db: Session = DB) -> dict[str, Any]:
    if service.unban(db, user_id, p.user_id) is None:
        raise NotFound("banned user not found")
    staffaudit.record(db, p, "account.unban", [user_id], ("user", user_id))
    return {"user_id": user_id, "status": "active"}


@router.post("/admin/provisioning/retry")
def retry(_: Principal = ADMIN, db: Session = DB) -> dict[str, int]:
    return {"retried": service.retry_failed(db)}


# ---- feed engine link (LIVE-002): the member's feed account is made by the engine at their first SSO sign-in;
# these routes get Agora a token for it through the engine's OAuth consent.
@router.get("/feed/link")
def feed_link_status(p: Principal = PRINCIPAL, db: Session = DB) -> dict[str, Any]:
    return feedlink.link_status(db, p.user_id)


@router.post("/feed/link")
def feed_link_start(p: Principal = HUMAN, db: Session = DB) -> dict[str, Any]:
    """Returns {authorize_url, expires_in}: open authorize_url in the member's browser."""
    try:
        return feedlink.start_link(db, p.user_id)
    except feedlink.LinkError as exc:
        raise HTTPException(exc.status, exc.reason) from exc


@router.get("/feed/callback", response_model=None)
def feed_link_callback(state: str = "", code: str | None = None, error: str | None = None,
                       db: Session = DB) -> JSONResponse | RedirectResponse:
    """The engine redirects the browser here. No bearer token: the single-use, short-lived state names the user.
    Errors are answered (not raised) so the used state is still committed."""
    done = get_settings().feed_link_done_url
    try:
        out = feedlink.finish_link(db, state, code, error)
    except feedlink.LinkError as exc:
        if done:
            return RedirectResponse(f"{done}?{urlencode({'feed': 'error', 'reason': exc.reason})}", status_code=303)
        return JSONResponse({"linked": False, "reason": exc.reason}, status_code=exc.status)
    if done:
        return RedirectResponse(f"{done}?feed=linked", status_code=303)
    return JSONResponse(out)
