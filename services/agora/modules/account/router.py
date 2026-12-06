from __future__ import annotations

import hmac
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


@router.post("/confirm-adult")
def confirm_adult(body: ConfirmAdult, p: Principal = HUMAN, db: Session = DB) -> dict[str, Any]:
    if not body.confirm:
        raise BadRequest("Agora is for adults: you must confirm you are 18 or older")
    user = db.get(User, p.user_id)
    if user is None:
        raise NotFound()
    if not user.adult_confirmed:
        user.adult_confirmed = True
        if user.status == "pending":
            user.status = "active"
        db.flush()
        events.publish(db, "user.adult_confirmed", {"user_id": user.id})
    return {"adult_confirmed": True}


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
