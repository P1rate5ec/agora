from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import (
    Principal,
    get_principal,
    is_recent_auth,
    reauth_detail,
    require_human,
    require_member_human,
)
from agora.core.db import get_db
from agora.core.errors import Forbidden, NotFound
from agora.core.ids import utcnow
from agora.fieldlimits import BLOB, ID
from agora.modules.staffaudit import api as staffaudit

from . import keys, sealing, service, stats, wire
from .models import VaultEntry, VaultKey, VaultShare

router = APIRouter(prefix="/vault", tags=["vault"])
REAUTH_ACTION = "replace your vault key"
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_human)]
Member = Annotated[Principal, Depends(require_member_human)]
Admin = Annotated[Principal, Depends(staffaudit.admin_human)]
ENTRIES_PATH = "/v1/vault/entries"


class KeyIn(BaseModel):
    public_key: str = Field(max_length=64)
    # fingerprint of the key being replaced; required to replace an existing key (GET .../fingerprint gives it)
    expected_fingerprint: str | None = Field(default=None, max_length=64)


class VerifyIn(BaseModel):
    fingerprint: str = Field(min_length=64, max_length=64)


class EntryIn(BaseModel):
    ciphertext: str = Field(max_length=BLOB)
    nonce: str = Field(max_length=32)
    owner_wrapped_key: dict[str, Any]
    sha256: str = Field(min_length=64, max_length=64)  # the content commitment, per commit_alg
    # "hmac-sha256-salted/v2" (default). "sha256" (legacy unkeyed hash) is refused for NEW entries unless the
    # operator opened a compatibility window (AGORA_VAULT_ALLOW_LEGACY_COMMITMENT=1); old entries stay readable.
    commit_alg: str = Field(default=service.COMMIT_V2, max_length=40)
    kind: str = Field(default="idea", max_length=32)
    encrypted_meta: dict[str, Any] | None = None


class ShareIn(BaseModel):
    recipient_id: str = Field(max_length=ID)
    wrapped_key: dict[str, Any]
    expires_at: datetime | None = None
    expires_in_hours: int | None = Field(default=None, ge=1, le=24 * 90)
    recipient_fingerprint: str | None = Field(default=None, max_length=64)  # fingerprint of the key wrapped to
    acknowledge_key_change: bool = False  # needed while the recipient's key changed recently


class ProofCheckIn(BaseModel):
    seal_id: str = Field(max_length=ID)
    sha256: str = Field(min_length=64, max_length=64)
    at: str = Field(max_length=40)
    entry_hash: str = Field(min_length=64, max_length=64)


class RewrapIn(BaseModel):
    owner_wrapped_key: dict[str, Any]


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


def _own_entry(db: Session, entry_id: str, p: Principal) -> VaultEntry:
    e = db.get(VaultEntry, entry_id)
    if e is None or e.owner_id != p.user_id:
        raise NotFound("entry not found")
    return e


@router.put("/keys/me")
def put_my_key(body: KeyIn, p: Member, db: DB) -> dict:
    # Recent sign-in from the shared core check (core/auth.py: Principal.auth_time from the verified token's
    # auth_time, iat as fallback; dev tokens fresh unless `at=`), same 5-minute window and answer as before.
    fresh = is_recent_auth(p)
    try:
        k, replaced = keys.set_key(db, p.user_id, body.public_key, body.expected_fingerprint, fresh)
    except ValueError as exc:
        raise _bad(exc) from exc
    except keys.KeyConflict as exc:
        cur = keys.get_key(db, p.user_id)
        raise HTTPException(status_code=409, detail={
            "code": "key_exists", "message": str(exc),
            "current_fingerprint": keys.fingerprint(cur.public_key) if cur else None}) from exc
    except keys.ReauthRequired as exc:
        raise HTTPException(status_code=401, detail=reauth_detail(REAUTH_ACTION)) from exc
    return {**keys.key_dict(k), "replaced": replaced}


@router.get("/keys/me/history")
def my_key_history(p: Me, db: DB) -> list[dict]:
    return keys.history(db, p.user_id)


def _visible_key(db: Session, user_id: str, p: Principal) -> VaultKey:
    k = service.get_key(db, user_id)
    if k is None or not service.can_see_key(db, p.user_id, user_id):
        raise NotFound("no vault key")
    return k


@router.get("/keys/{user_id}")
def get_key(user_id: str, p: Me, db: DB) -> dict:
    return keys.key_dict(_visible_key(db, user_id, p))


@router.get("/keys/{user_id}/fingerprint")
def key_fingerprint(user_id: str, p: Me, db: DB) -> dict:
    """Fingerprint, when it last changed, and whether I verified it (verified | unverified | changed)."""
    return keys.fingerprint_info(db, p.user_id, _visible_key(db, user_id, p))


@router.get("/keys/{user_id}/safety-number")
def key_safety_number(user_id: str, p: Me, db: DB) -> dict:
    """The number both people see for the pair (my key, their key). Compare it by call or in person."""
    theirs = _visible_key(db, user_id, p)
    mine = service.get_key(db, p.user_id)
    if mine is None:
        raise NotFound("register your own vault key first")
    return {"user_id": user_id, "safety_number": keys.safety_number(mine.public_key, theirs.public_key),
            "my_fingerprint": keys.fingerprint(mine.public_key), "their_fingerprint": keys.fingerprint(theirs.public_key)}


@router.post("/keys/{user_id}/verify")
def verify_key(user_id: str, body: VerifyIn, p: Member, db: DB) -> dict:
    try:
        return keys.verify(db, p.user_id, _visible_key(db, user_id, p), body.fingerprint)
    except keys.KeyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/keys/{user_id}/verify")
def unverify_key(user_id: str, p: Member, db: DB) -> dict:
    keys.unverify(db, p.user_id, user_id)
    return {"verified": False}


@router.get("/limits")
def limits(p: Me) -> dict:
    """What fits in one entry, so a client can say so before it encrypts and uploads."""
    return {"max_content_bytes": wire.max_content_bytes("POST", ENTRIES_PATH, BLOB),
            "max_share_days": service.MAX_SHARE_DAYS}


@router.get("/stats")
def usage(p: Admin, db: DB, days: Annotated[int, Query(ge=1, le=365)] = 30) -> dict:
    """Counts only (staff): is the vault used, shared and recoverable?"""
    return stats.outcomes(db, days)


@router.post("/entries")
def create_entry(body: EntryIn, p: Member, db: DB) -> dict:
    try:
        e = service.create_entry(db, p.user_id, body.ciphertext, body.nonce, body.owner_wrapped_key, body.sha256,
                                 body.kind, body.encrypted_meta, body.commit_alg)
    except ValueError as exc:
        raise _bad(exc) from exc
    except service.RateLimited as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return service.entry_dict(db, e, include_content=False)


@router.get("/entries")
def list_entries(p: Me, db: DB, limit: Annotated[int, Query(ge=1, le=200)] = 100,
                 offset: Annotated[int, Query(ge=0, le=10_000)] = 0) -> list[dict]:
    return service.list_entries(db, p.user_id, limit, offset)


@router.get("/entries/{entry_id}")
def get_entry(entry_id: str, p: Me, db: DB) -> dict:
    return service.entry_dict(db, _own_entry(db, entry_id, p))


@router.put("/entries/{entry_id}/owner-key")
def rewrap_entry(entry_id: str, body: RewrapIn, p: Member, db: DB) -> dict:
    """After replacing my vault key: my client opened the entry key with the old key and wrapped it to the new one."""
    e = service.lock_entry(db, entry_id, p.user_id)
    try:
        service.rewrap_entry(db, e, body.owner_wrapped_key)
    except ValueError as exc:
        raise _bad(exc) from exc
    return service.entry_dict(db, e, include_content=False)


@router.delete("/entries/{entry_id}")
def delete_entry(entry_id: str, p: Human, db: DB) -> dict:
    service.delete_entry(db, service.lock_entry(db, entry_id, p.user_id))
    return {"deleted": True}


@router.post("/proofs/check")
def check_proof(body: ProofCheckIn, p: Me, db: DB) -> dict:
    """Is the time stamp in a proof file the one in Agora's record? The content and its salt are never sent here."""
    try:
        service.allow(db, p.user_id, "vault.proof_check", service.PROOF_CHECKS_PER_DAY)
    except service.RateLimited as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    try:
        return sealing.check_record(db, body.seal_id, body.sha256, body.at, body.entry_hash)
    except ImportError as exc:
        raise NotFound("sealing unavailable") from exc


@router.get("/entries/{entry_id}/proof")
def entry_proof(entry_id: str, p: Me, db: DB) -> dict:
    e = _own_entry(db, entry_id, p)
    try:
        from agora.modules.seal import api as seal_api
    except ImportError as exc:
        raise NotFound("sealing unavailable") from exc
    bundle = seal_api.proof_bundle(db, e.seal_id) if e.seal_id else None
    if bundle is None:
        raise NotFound("no proof")
    info = service.commit_info(e)
    if not info["commitment_legacy"]:
        info["how_to_verify"] = ("sha256 here is HMAC-SHA256(key=commit_salt, 'agora-vault/v2|commit|' + content), not a "
                                 "plain SHA-256: reveal the content and this entry's commit_salt (from its encrypted "
                                 "meta) and check with verify_commitment (vault/protocol.py); compare the result with "
                                 "the bundle's sha256 to use the seal tools.")
    return {**bundle, "commitment": info}


@router.post("/entries/{entry_id}/shares")
def share_entry(entry_id: str, body: ShareIn, p: Member, db: DB) -> dict:
    e = service.lock_entry(db, entry_id, p.user_id)
    try:
        s = service.create_share(db, e, body.recipient_id, body.wrapped_key, body.expires_at, body.expires_in_hours,
                                 body.recipient_fingerprint, body.acknowledge_key_change)
    except keys.KeyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        raise Forbidden(str(exc)) from exc
    except service.RateLimited as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise _bad(exc) from exc
    return service.share_dict(s)


@router.get("/entries/{entry_id}/shares")
def list_shares(entry_id: str, p: Me, db: DB) -> list[dict]:
    return service.shares_of_entry(db, _own_entry(db, entry_id, p))


@router.get("/entries/{entry_id}/access-log")
def access_log(entry_id: str, p: Me, db: DB) -> list[dict]:
    return service.access_log(db, _own_entry(db, entry_id, p))


@router.post("/shares/{share_id}/revoke")
def revoke(share_id: str, p: Me, db: DB) -> dict:
    s = db.execute(select(VaultShare).where(VaultShare.id == share_id).with_for_update()).scalar_one_or_none()
    if s is None or s.owner_id != p.user_id:
        raise NotFound("share not found")
    if s.revoked_at is None:
        s.revoked_at = utcnow()
        db.flush()
    return service.share_dict(s)


@router.get("/shared-with-me")
def shared_with_me(p: Me, db: DB) -> list[dict]:
    return service.shared_with(db, p.user_id)


@router.get("/shares/{share_id}/content", response_model=None)
def share_content(share_id: str, p: Member, db: DB) -> dict | JSONResponse:
    s = db.get(VaultShare, share_id)
    if s is None or s.recipient_id != p.user_id:
        raise NotFound("share not found")
    try:
        return service.open_share(db, s, p.user_id)
    except PermissionError as exc:
        # return (not raise) so get_db commits the denied-access log entry
        return JSONResponse(status_code=410, content={"detail": str(exc)})
    except LookupError as exc:
        raise NotFound(str(exc)) from exc


from .recovery_router import router as _recovery_router

router.include_router(_recovery_router)
