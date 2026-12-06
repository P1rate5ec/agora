"""Routes under /v1/notifications."""
from __future__ import annotations

import base64
import hmac
import os
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal
from agora.core.db import get_db

from . import providers, service
from .models import NotificationItem

router = APIRouter(prefix="/notifications", tags=["notifications"])
CURRENT = Depends(get_principal)
DB = Depends(get_db)
LIMIT = Query(30, ge=1, le=100)
TOKEN_Q = Query(min_length=1)


def _item(i: NotificationItem) -> dict:
    return {"id": i.id, "kind": i.kind, "title": i.title, "body": i.body, "data": i.data, "source": i.source,
            "read": i.read_at is not None, "read_at": i.read_at.isoformat() if i.read_at else None,
            "created_at": i.created_at.isoformat()}


def _prefs(p) -> dict:
    return {"kinds": p.kinds or {}, "defaults": service.DEFAULT_FLAGS, "quiet_start": p.quiet_start,
            "quiet_end": p.quiet_end, "timezone": p.timezone, "push_include_body": p.push_include_body}


@router.get("")
def list_notifications(unread_only: bool = False, limit: int = LIMIT, before: datetime | None = None,
                       p: Principal = CURRENT, db: Session = DB):
    items = service.list_items(db, p.user_id, unread_only=unread_only, limit=limit, before=before)
    nxt = items[-1].created_at.isoformat() if len(items) == limit else None
    return {"items": [_item(i) for i in items], "unread_count": service.unread_count(db, p.user_id), "next_before": nxt}


@router.get("/unread-count")
def unread(p: Principal = CURRENT, db: Session = DB):
    return {"unread_count": service.unread_count(db, p.user_id)}


@router.post("/read-all")
def read_all(p: Principal = CURRENT, db: Session = DB):
    return {"marked": service.mark_all_read(db, p.user_id), "unread_count": 0}


class PrefsIn(BaseModel):
    kinds: dict[str, dict[str, bool]] | None = None
    quiet_start: str | None = None
    quiet_end: str | None = None
    clear_quiet: bool = False
    timezone: str | None = None
    push_include_body: bool | None = None


@router.get("/preferences")
def get_preferences(p: Principal = CURRENT, db: Session = DB):
    return _prefs(service.get_prefs(db, p.user_id))


@router.put("/preferences")
def put_preferences(body: PrefsIn, p: Principal = CURRENT, db: Session = DB):
    return _prefs(service.update_prefs(db, p.user_id, kinds=body.kinds, quiet_start=body.quiet_start,
                                       quiet_end=body.quiet_end, timezone_name=body.timezone,
                                       push_include_body=body.push_include_body, clear_quiet=body.clear_quiet))


class DeviceIn(BaseModel):
    platform: str
    token: str = Field(min_length=1, max_length=4096)
    app_version: str = ""


@router.post("/devices", status_code=201)
def add_device(body: DeviceIn, p: Principal = CURRENT, db: Session = DB):
    d = service.register_device(db, p.user_id, body.platform, body.token, body.app_version)
    return {"id": d.id, "platform": d.platform, "app_version": d.app_version}


@router.delete("/devices")
def delete_device(token: str = TOKEN_Q, p: Principal = CURRENT,
                  db: Session = DB):
    return {"removed": service.remove_device(db, p.user_id, token)}


@router.post("/{item_id}/read")
def read_one(item_id: str, p: Principal = CURRENT, db: Session = DB):
    return _item(service.mark_read(db, p.user_id, item_id))


# ---- Zulip push bouncer compatibility (shape partly UNVERIFIED, see README) -------------------

def _relay_secret_ok(authorization: str | None, x_secret: str | None) -> bool:
    secret = os.environ.get("AGORA_ZULIP_RELAY_SECRET", "")
    if not secret:
        raise HTTPException(503, "zulip relay is not configured")
    supplied = [x_secret or ""]
    if authorization and authorization.lower().startswith("basic "):
        try:  # Zulip servers authenticate to a bouncer with HTTP basic auth "<server uuid>:<api key>"
            supplied.append(base64.b64decode(authorization[6:]).decode().split(":", 1)[-1])
        except ValueError:
            return False
    return any(hmac.compare_digest(s.encode(), secret.encode()) for s in supplied if s)


@router.post("/relay/zulip")
def relay_zulip(payload: dict[str, Any], authorization: str | None = Header(default=None),
                x_agora_relay_secret: str | None = Header(default=None)):
    """Receives what a self-hosted Zulip server forwards to its push bouncer and delivers it to the tokens it lists.

    Expected body (unverified against a live server): {apple_devices: [token], android_devices: [token],
    apns_payload: {...}, gcm_payload: {...}, gcm_options: {...}}. Zulip applies the user's content-privacy
    setting before forwarding, so the payload is passed through unchanged.
    """
    if not _relay_secret_ok(authorization, x_agora_relay_secret):
        raise HTTPException(401, "bad relay secret")
    counts = {"apple": 0, "android": 0}
    deleted: dict[str, list[str]] = {"apple_devices": [], "android_devices": []}
    for key, platform, raw_key, label in (("apple_devices", "ios", "apns_payload", "apple"),
                                          ("android_devices", "android", "gcm_payload", "android")):
        raw = payload.get(raw_key)
        for token in (payload.get(key) or [])[:100]:
            if not isinstance(raw, dict) or not isinstance(token, str):
                continue
            res = providers.provider_for(platform).send(str(token), providers.PushMessage(title="", raw=raw))
            if res.status == providers.OK:
                counts[label] += 1
            elif res.status == providers.UNREGISTERED:
                deleted[key].append(token)
    return {"result": "success", "msg": "", "total_apple_devices": counts["apple"],
            "total_android_devices": counts["android"], "deleted_devices": deleted}
