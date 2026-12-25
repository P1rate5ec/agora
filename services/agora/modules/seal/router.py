from __future__ import annotations

import base64
import binascii
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_member_human
from agora.core.config import get_settings
from agora.core.db import get_db
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.fieldlimits import CODE, ID
from agora.modules.staffaudit import api as staffaudit

from . import crypto, member, policy, service, signing, timestamping
from .models import ChainEntry, Seal
from .verify import verify_bundle

router = APIRouter(prefix="/seal", tags=["seal"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_member_human)]
Admin = Annotated[Principal, Depends(staffaudit.admin_human)]
NO_KEY = "stored content cannot be used on this server right now"


class _SealIn(BaseModel):
    kind: str = Field(default="generic", max_length=64)
    title: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=2000)
    meta: dict = Field(default_factory=dict)
    release_policy: dict | None = None


class HashSealIn(_SealIn):
    sha256: str = Field(min_length=64, max_length=64)
    commit_alg: str = Field(default=service.COMMIT_PLAIN, max_length=CODE)
    # The secret code of a blinded seal, sent only when the member asks Agora to keep a copy for them.
    salt: str | None = Field(default=None, min_length=64, max_length=64)


class PayloadSealIn(_SealIn):
    payload_b64: str = Field(min_length=1, max_length=950_000)


class VerifyIn(BaseModel):
    sha256: str = Field(min_length=64, max_length=64)


class BundleVerifyIn(BaseModel):
    bundle: dict
    sha256: str | None = Field(default=None, min_length=64, max_length=64)


class ReplaceIn(BaseModel):
    old_user_id: str = Field(min_length=1, max_length=ID)
    new_user_id: str = Field(min_length=1, max_length=ID)


def _create(db: Session, p: Principal, body: _SealIn, sha256: str | None, payload: bytes | None,
            commit_alg: str = service.COMMIT_PLAIN, salt: str | None = None) -> dict:
    if body.release_policy and p.is_agent:
        raise Forbidden("AI agents cannot set release rules")
    try:
        seal = member.create(db, p.user_id, sha256=sha256, payload=payload, kind=body.kind, title=body.title,
                             note=body.note, meta=body.meta, release_policy=body.release_policy, commit_alg=commit_alg,
                             salt=salt)
    except crypto.KeyUnavailable as exc:
        raise HTTPException(status_code=503, detail=NO_KEY) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return member.view(db, seal, p.user_id)


@router.post("/hash")
def create_hash_seal(body: HashSealIn, p: Me, db: DB) -> dict:
    """Hash-only seal: the content never reaches the server."""
    return _create(db, p, body, body.sha256, None, body.commit_alg, body.salt)


@router.post("/payload")
def create_payload_seal(body: PayloadSealIn, p: Human, db: DB) -> dict:
    """Keep the content too, encrypted with a key the server holds (NOT end-to-end), so a release rule can open it."""
    try:
        data = base64.b64decode(body.payload_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BadRequest("the content could not be read") from exc
    return _create(db, p, body, None, data)


@router.get("/mine")
def my_seals(p: Me, db: DB, limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0, le=100_000)) -> list[dict]:
    return member.mine(db, p.user_id, limit, offset)


@router.get("/shared")
def shared_seals(p: Me, db: DB, limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0, le=100_000)) -> list[dict]:
    """Seals waiting for my approval or released to me."""
    return member.shared_with(db, p.user_id, limit, offset)


@router.get("/keys")
def keys(p: Me) -> dict:
    """Public keys Agora signs proof files with (current and earlier)."""
    return {"algorithm": "ed25519", "domain": signing.DOMAIN, "keys": signing.public_keys()}


@router.get("/chain")
def chain_head(p: Me, db: DB) -> dict:
    """The newest link of the public log, to write down or compare. Nothing about whose seals are in it."""
    head = db.execute(select(ChainEntry).order_by(ChainEntry.seq.desc()).limit(1)).scalar_one_or_none()
    outside = [t.method for t in timestamping.configured_timestampers() if t.method != "local_chain"]
    return {"length": head.seq if head else 0, "head_hash": head.entry_hash if head else timestamping.GENESIS,
            "at": head.at if head else None, "outside_timestamps": outside}


@router.get("/chain/verify")
def chain_verify(p: Admin, db: DB) -> dict:
    """Staff: recompute the whole chain and compare every seal with its entry."""
    return timestamping.verify_chain(db)


@router.get("/{seal_id}")
def get_seal(seal_id: str, p: Me, db: DB) -> dict:
    return member.view(db, member.get(db, seal_id, p.user_id), p.user_id)


@router.delete("/{seal_id}", status_code=204)
def erase_seal(seal_id: str, p: Human, db: DB) -> None:
    member.erase(db, seal_id, p.user_id)


@router.post("/{seal_id}/approve")
def approve(seal_id: str, p: Human, db: DB) -> dict:
    return member.view(db, member.approve(db, seal_id, p.user_id), p.user_id)


@router.delete("/{seal_id}/approve")
def take_back_approval(seal_id: str, p: Human, db: DB) -> dict:
    return member.view(db, member.take_back(db, seal_id, p.user_id), p.user_id)


@router.post("/{seal_id}/approvers/replace")
def replace_approver(seal_id: str, body: ReplaceIn, p: Human, db: DB) -> dict:
    return member.view(db, member.replace_approver(db, seal_id, p.user_id, body.old_user_id, body.new_user_id), p.user_id)


@router.post("/{seal_id}/check-in")
def check_in(seal_id: str, p: Human, db: DB) -> dict:
    return member.view(db, member.check_in(db, seal_id, p.user_id), p.user_id)


@router.post("/{seal_id}/verify")
def verify(seal_id: str, body: VerifyIn, p: Me, db: DB) -> dict:
    seal = member.value_known(db, seal_id, p.user_id)
    given = body.sha256.lower()
    matches = given == seal.sha256
    if not matches and seal.salt_sealed and seal.owner_id == p.user_id and service.HEX64.match(given):
        matches = service.salted_commitment(given, _open(crypto.unwrap_text, seal.id, seal.salt_sealed)) == seal.sha256
    return {"seal_id": seal.id, "matches": matches}


@router.get("/{seal_id}/proof")
def proof(seal_id: str, p: Me, db: DB, response: Response) -> dict:
    """The self-contained proof file. The owner's copy carries the secret code of a blinded seal, if Agora keeps it."""
    response.headers["Cache-Control"] = "no-store"
    seal = member.value_known(db, seal_id, p.user_id)
    salt = None
    opened = service.is_released(seal) and p.user_id in policy.audience(seal.release_policy) and seal.origin == "member"
    if seal.salt_sealed and (seal.owner_id == p.user_id or opened):
        salt = _open(crypto.unwrap_text, seal.id, seal.salt_sealed)
    return service.proof_bundle(db, seal, salt)


@router.get("/{seal_id}/payload")
def payload(seal_id: str, p: Me, db: DB, response: Response) -> dict:
    """Stored content (base64): the owner any time; the people the rule names once it is met."""
    response.headers["Cache-Control"] = "no-store"
    seal: Seal = member.get(db, seal_id, p.user_id)
    if seal.ciphertext is None:
        raise NotFound("no stored payload (hash-only seal)")
    if seal.owner_id != p.user_id:
        if seal.origin != "member":
            raise Forbidden("this seal was made by another Agora feature; open it there")
        service.mark_if_released(db, seal)
        if not service.is_released(seal):
            raise Forbidden("not released yet")
    data = _open(service.decrypt_payload, seal) or b""
    return {"seal_id": seal.id, "payload_b64": base64.b64encode(data).decode(),
            "filename": str((seal.meta or {}).get("filename") or "")[:200]}


def _open(fn, *args):  # type: ignore[no-untyped-def]
    try:
        return fn(*args)
    except crypto.KeyUnavailable as exc:
        raise Conflict(NO_KEY) from exc


@router.post("/verify-bundle")
def verify_bundle_route(body: BundleVerifyIn, p: Me, db: DB) -> dict:
    """Checks a proof file against Agora's published keys and says whether its entry is in Agora's chain. `ok` needs one
    of the two: a file that only fits together could have been made, and dated, by anybody."""
    keys = [k["public_key"] for k in signing.public_keys() if not (k["test_key"] and get_settings().is_production)]
    out = verify_bundle(body.bundle, sha256_hex=body.sha256, public_keys=keys)
    passed = {c["name"]: c["ok"] for c in out["checks"]}
    raw = body.bundle.get("proofs")
    first = next((x for x in raw if isinstance(x, dict) and x.get("method") == "local_chain"), {}) if isinstance(raw, list) else {}
    data = first.get("data") if isinstance(first.get("data"), dict) else {}
    entry_hash = data.get("entry_hash")
    row = db.execute(select(ChainEntry).where(ChainEntry.entry_hash == entry_hash)).scalar_one_or_none() \
        if isinstance(entry_hash, str) and len(entry_hash) == 64 else None
    known = row is not None and row.sha256 == body.bundle.get("sha256") and passed["local_chain"]
    ok = out["ok"] or (known and all(v for k, v in passed.items() if k in ("content_hash", "local_chain", "rfc3161")))
    return {**out, "ok": ok, "made_by_agora": bool(out["made_by_agora"] or known), "in_agora_chain": known}
