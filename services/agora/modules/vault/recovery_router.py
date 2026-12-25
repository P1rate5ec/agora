"""Routes for vault key recovery (mounted by router.py under /v1/vault). Humans who passed the age check only:
an AI agent can never back up, recover, approve or cancel."""
from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, is_recent_auth, reauth_detail, require_member_human
from agora.core.db import get_db
from agora.core.errors import Conflict, Forbidden, NotFound

from . import backups, recovery
from .models import VaultBackup

router = APIRouter()
REAUTH_ACTION = "change your vault recovery key"
CONTACTS_ACTION = "change your trusted contacts"
ASK_WITHIN = timedelta(minutes=5)
# Writing the new recovery key down takes a while: what the page checked a moment ago still counts when it saves.
SAVE_WITHIN = timedelta(minutes=20)
DB = Annotated[Session, Depends(get_db)]
Member = Annotated[Principal, Depends(require_member_human)]


class BackupIn(BaseModel):
    version: int = 1
    ciphertext: str = Field(max_length=backups.MAX_BACKUP_B64)
    nonce: str = Field(max_length=32)
    key_check: str = Field(max_length=64)
    key_fingerprint: str | None = Field(default=None, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")  # of the vault key inside
    expected_key_check: str | None = Field(default=None, max_length=64)  # of the backup being replaced


class ShareIn(BaseModel):
    contact_id: str = Field(max_length=64)
    envelope: dict[str, Any]
    recipient_fingerprint: str = Field(min_length=64, max_length=64)  # of the key the piece was wrapped to
    acknowledge_key_change: bool = False  # needed while the contact's key changed recently


class ContactsIn(BaseModel):
    threshold: int = Field(ge=2, le=recovery.MAX_CONTACTS)
    shares: list[ShareIn] = Field(max_length=recovery.MAX_CONTACTS)


class RequestIn(BaseModel):
    temp_public_key: str = Field(max_length=64)


class ApproveIn(BaseModel):
    envelope: dict[str, Any]


def _call(fn, *args):
    try:
        return fn(*args)
    except backups.SignInAgain as exc:
        raise HTTPException(status_code=401, detail=reauth_detail(REAUTH_ACTION)) from exc
    except (recovery.RecoveryConflict, backups.BackupConflict) as exc:
        raise Conflict(str(exc)) from exc
    except recovery.RateLimited as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except PermissionError as exc:
        raise Forbidden(str(exc)) from exc
    except LookupError as exc:
        raise NotFound(str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------- recovery-key backup ----------

def _view(db: Session, b: VaultBackup, p: Principal) -> dict:
    """`can_change`: signed in recently enough to replace or delete it, so the page can ask before making a new key."""
    return {**backups.backup_dict(db, b), "can_change": is_recent_auth(p, ASK_WITHIN)}


@router.put("/keys/me/backup")
def put_backup(body: BackupIn, p: Member, db: DB) -> dict:
    """The first backup, or a replacement: that one needs `expected_key_check` and a recent sign-in."""
    b = _call(backups.put_backup, db, p.user_id, body.ciphertext, body.nonce, body.key_check, body.version,
              body.key_fingerprint, body.expected_key_check, is_recent_auth(p, SAVE_WITHIN))
    return _view(db, b, p)


@router.get("/keys/me/backup")
def get_backup(p: Member, db: DB) -> dict:
    b = backups.get_backup(db, p.user_id)
    if b is None:
        raise NotFound("no backup")
    return _view(db, b, p)


def _recent(p: Principal, action: str = REAUTH_ACTION, within: timedelta = ASK_WITHIN) -> None:
    if not is_recent_auth(p, within):
        raise HTTPException(status_code=401, detail=reauth_detail(action))


@router.delete("/keys/me/backup")
def delete_backup(p: Member, db: DB) -> dict:
    """Turns recovery off: also deletes backups of earlier vault keys and the trusted contacts."""
    _recent(p)
    return {"deleted": backups.delete_backup(db, p.user_id)}


@router.delete("/keys/me/backup/previous")
def delete_previous_backups(p: Member, db: DB) -> dict:
    """Only the backups of earlier vault keys."""
    _recent(p)
    return {"deleted": backups.delete_previous(db, p.user_id)}


# ---------- trusted contacts ----------

@router.put("/recovery/contacts")
def put_contacts(body: ContactsIn, p: Member, db: DB) -> dict:
    """Needs a recent sign-in: the server cannot see whether the pieces are any good, so a stolen session could replace
    them with useless ones. Comparing safety numbers takes a while, hence SAVE_WITHIN."""
    _recent(p, CONTACTS_ACTION, SAVE_WITHIN)
    rs = _call(recovery.put_contacts, db, p.user_id, body.threshold, [s.model_dump() for s in body.shares])
    return recovery.set_dict(db, rs)


@router.get("/recovery/contacts")
def get_contacts(p: Member, db: DB) -> dict:
    """`can_change`: signed in recently enough to choose or remove them, so the page can ask first."""
    can_change = is_recent_auth(p, ASK_WITHIN)
    rs = recovery.get_set(db, p.user_id)
    if rs is None:
        return {"threshold": None, "contacts": [], "matches_backup": False, "updated_at": None, "can_change": can_change}
    return {**recovery.set_dict(db, rs), "can_change": can_change}


@router.delete("/recovery/contacts")
def delete_contacts(p: Member, db: DB) -> dict:
    _recent(p, CONTACTS_ACTION)
    recovery.remove_contacts(db, p.user_id)
    return {"deleted": True}


@router.get("/recovery/held")
def held(p: Member, db: DB) -> list[dict]:
    return recovery.held_for_others(db, p.user_id)


@router.delete("/recovery/held/{owner_id}")
def stop_holding(owner_id: str, p: Member, db: DB) -> dict:
    if not recovery.stop_holding(db, p.user_id, owner_id):
        raise NotFound("you hold no recovery piece for this member")
    return {"held": False}


# ---------- recovery requests ----------

@router.post("/recovery/requests")
def create_request(body: RequestIn, p: Member, db: DB) -> dict:
    r = _call(recovery.create_request, db, p.user_id, body.temp_public_key)
    return recovery.request_dict(db, r)


@router.get("/recovery/requests/mine")
def my_request(p: Member, db: DB) -> dict | None:
    r = recovery.latest_request(db, p.user_id)
    return recovery.request_dict(db, r) if r else None


@router.get("/recovery/requests/incoming")
def incoming(p: Member, db: DB) -> list[dict]:
    return recovery.incoming(db, p.user_id)


@router.get("/recovery/requests/{request_id}")
def get_request(request_id: str, p: Member, db: DB) -> dict:
    return recovery.request_dict(db, _call(recovery.own_request, db, p.user_id, request_id))


@router.post("/recovery/requests/{request_id}/cancel")
def cancel(request_id: str, p: Member, db: DB) -> dict:
    r = _call(recovery.own_request, db, p.user_id, request_id)
    _call(recovery.cancel, db, r)
    return recovery.request_dict(db, r)


@router.post("/recovery/requests/{request_id}/complete")
def complete(request_id: str, p: Member, db: DB) -> dict:
    r = _call(recovery.own_request, db, p.user_id, request_id)
    _call(recovery.complete, db, r)
    return recovery.request_dict(db, r)


@router.post("/recovery/requests/{request_id}/approve")
def approve(request_id: str, body: ApproveIn, p: Member, db: DB) -> dict:
    x = _call(recovery.respond, db, request_id, p.user_id, "approved", body.envelope)
    return {"request_id": x.request_id, "decision": x.decision}


@router.post("/recovery/requests/{request_id}/decline")
def decline(request_id: str, p: Member, db: DB) -> dict:
    x = _call(recovery.respond, db, request_id, p.user_id, "declined", None)
    return {"request_id": x.request_id, "decision": x.decision}

