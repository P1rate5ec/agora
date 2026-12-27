"""The deposited material and how its key is protected.

Two ways, chosen per version:
- threshold: the depositor's browser encrypts the material and splits the key (Shamir, `agora-vault-recovery/v1`
  shares: web/src/lib/crypto/recovery.ts makeShareEnvelopes), each piece wrapped to one release agent's vault key.
  Agora stores wrapped pieces it cannot open and gives a piece back to its agent only once a release is due.
- server: Agora holds the key under seal and opens it when k agents have approved. Agora could technically read it.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden

from . import people
from .common import seal, vault
from .models import IwvAgent, IwvDeposit, IwvHandover

HEX64 = re.compile(r"^[0-9a-f]{64}$")
SHARE_REF = re.compile(r"^[A-Za-z0-9:_-]{16,64}$")
MAX_AGENTS = 10
MAX_INLINE = 900_000  # base64 characters; the API's request limit is 1 MiB


@dataclass
class Share:
    agent_id: str
    envelope: dict
    fingerprint: str


@dataclass
class Protection:
    """What the client sends to protect a key: `key_b64` (server) or `shares` + `share_ref` (threshold)."""

    key_b64: str | None = None
    shares: list[Share] = field(default_factory=list)
    share_ref: str = ""
    owner_envelope: dict | None = None

    @property
    def mode(self) -> str:
        return "threshold" if self.shares else "server"


def check_sha(value: str) -> str:
    sha = (value or "").lower()
    if not HEX64.match(sha):
        raise BadRequest("the fingerprint must be a SHA-256 hex digest")
    return sha


def _b64(value: object, lo: int, hi: int, what: str) -> bytes:
    try:
        raw = base64.b64decode(str(value), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BadRequest(f"{what} must be base64") from exc
    if not lo <= len(raw) <= hi:
        raise BadRequest(f"{what} must be {lo}..{hi} bytes")
    return raw


def check_envelope(env: object) -> dict:
    """An agora-vault/v1 envelope of a small payload. Only its shape can be checked: Agora cannot open it."""
    if not isinstance(env, dict) or env.get("v") != 1 or not isinstance(env.get("alg"), str) or len(env["alg"]) > 64:
        raise BadRequest("a wrapped key piece must be an agora-vault/v1 envelope")
    _b64(env.get("epk"), 32, 32, "envelope epk")
    _b64(env.get("nonce"), 12, 12, "envelope nonce")
    _b64(env.get("ct"), 17, 2048, "envelope ct")
    return {k: env[k] for k in ("v", "alg", "epk", "nonce", "ct")}


def check_agents(agents: list[str], k: int) -> list[str]:
    ids = list(dict.fromkeys(agents))
    if not 2 <= len(ids) <= MAX_AGENTS or not 2 <= k <= len(ids):
        raise BadRequest(f"need 2 to {MAX_AGENTS} release agents, and between 2 and all of them to agree")
    return ids


def check_location(loc: dict | None) -> dict:
    out = {}
    for name, limit in (("uri", 2000), ("provider", 200), ("size", 40), ("notes", 1000)):
        v = (loc or {}).get(name)
        if v not in (None, ""):
            out[name] = str(v)[:limit]
    return out


def set_material(d: IwvDeposit, sha256: str, ciphertext_b64: str | None, location: dict | None) -> None:
    """The encrypted copy: kept here when small (checked against its fingerprint), else only where to find it."""
    sha, loc = check_sha(sha256), check_location(location)
    if ciphertext_b64:
        if len(ciphertext_b64) > MAX_INLINE:
            raise BadRequest("too large for Agora to keep: store the encrypted copy yourself and give its address")
        raw = _b64(ciphertext_b64, 29, MAX_INLINE, "the encrypted copy")
        if hashlib.sha256(raw).hexdigest() != sha:
            raise BadRequest("the encrypted copy does not match its fingerprint")
    elif not loc.get("uri"):
        raise BadRequest("say where the encrypted copy is kept: without it a release would hand over nothing")
    d.artifact_sha256, d.ciphertext, d.ciphertext_location = sha, ciphertext_b64 or None, loc


def has_copy(db: Session, deposit_id: str) -> bool:
    """Whether Agora keeps the encrypted copy, without loading it (up to 900 kB)."""
    return db.execute(select(IwvDeposit.id).where(IwvDeposit.id == deposit_id,
                                                  IwvDeposit.ciphertext.is_not(None))).first() is not None


def seal_owner(d: IwvDeposit) -> str:
    """The key's seal belongs to the deposit version, not to a person: nobody can open or approve it through the seal
    routes, it survives the depositor's account, and it can be destroyed when it is replaced or cancelled."""
    return f"iwv:{d.id}:{d.version}"


def _fingerprint_of(db: Session, user_id: str) -> str | None:
    return vault().key_fingerprint(db, user_id)


def check_protection(db: Session, agents: list[str], p: Protection) -> dict[str, Share]:
    """Every rule about the key, before anything is changed. Returns the pieces by release agent."""
    if bool(p.key_b64) == bool(p.shares):
        raise BadRequest("send either the key pieces for the release agents or a key for Agora to seal")
    by_agent: dict[str, Share] = {}
    if p.shares:
        by_agent = {s.agent_id: s for s in p.shares}
        if len(p.shares) != len(agents) or set(by_agent) != set(agents):
            raise BadRequest("every release agent needs exactly one key piece")
        if not SHARE_REF.match(p.share_ref):
            raise BadRequest("the key pieces need a reference of 16 to 64 characters")
        for uid in agents:
            now = _fingerprint_of(db, uid)
            if now is None:
                raise Conflict("a release agent has not set up a vault key yet")
            if now != by_agent[uid].fingerprint.lower():
                raise Conflict("a release agent's vault key changed: load the page again and repeat this step")
            check_envelope(by_agent[uid].envelope)
        if p.owner_envelope:
            check_envelope(p.owner_envelope)
    else:
        _b64(p.key_b64, 16, 4096, "key")
    return by_agent


def protect(db: Session, d: IwvDeposit, by: str, agents: list[str], k: int, p: Protection) -> None:
    """Set the key protection and the named agents for the deposit's current version. An agent who stays keeps their
    acceptance; approvals and earlier key pieces are gone."""
    by_agent = check_protection(db, agents, p)
    wipe_key(db, d)
    rows = {a.user_id: a for a in db.execute(select(IwvAgent).where(IwvAgent.deposit_id == d.id)).scalars()}
    for uid, row in rows.items():
        if uid not in agents:
            db.delete(row)
    for uid in agents:
        row = rows.get(uid)
        if row is None:
            row = IwvAgent(deposit_id=d.id, user_id=uid, accepted=False)
            db.add(row)
        s = by_agent.get(uid)
        row.envelope = check_envelope(s.envelope) if s else None
        row.key_fingerprint = s.fingerprint.lower() if s else ""
        row.approved_at = None
    d.k, d.mode = k, p.mode
    if p.shares:
        d.share_ref = p.share_ref
        d.owner_envelope = {"by": by, "envelope": check_envelope(p.owner_envelope)} if p.owner_envelope else None
    else:
        key = _b64(p.key_b64, 16, 4096, "key")
        d.key_seal_id = seal().seal_payload(
            db, seal_owner(d), key, "ifwevanish_key", {"deposit_id": d.id}, store_ciphertext=True,
            release_policy={"type": "k_of_n", "approvers": [seal_owner(d)], "k": 1})["seal_id"]
    db.flush()


def _may_open(db: Session, d: IwvDeposit, by: str, approved: set[str]) -> bool:
    """Before the release: only one of the k agents who approved, with the challenge window over. After it: only
    someone the deposit is released to."""
    if d.state == "releasable":
        return by in approved and len(approved) >= max(d.k, 1)
    return d.state == "released" and any(b.user_id == by for b in people.recipients_of(db, d))


def open_server_key(db: Session, d: IwvDeposit, by: str) -> bytes | None:
    """Open the sealed key for `by`. The state, the k approvals and the caller are checked here, whatever the caller
    checked before. Deposits made before 2026-12-25 named the agents on the seal itself: only those who really
    approved are recorded there."""
    s = seal().get_seal(db, d.key_seal_id) if d.key_seal_id else None
    if s is None:
        return None
    approved = {a.user_id for a in people.agents_of(db, d.id) if a.approved_at is not None}
    if not _may_open(db, d, by, approved):
        raise Forbidden("this deposit is not released to you")
    for who in (s.get("release_policy") or {}).get("approvers") or []:
        if seal().is_released(db, d.key_seal_id):
            break
        if who == seal_owner(d) or who in approved:
            seal().approve_release(db, d.key_seal_id, who)
    return seal().release_payload(db, d.key_seal_id)


def same_server_key(db: Session, d: IwvDeposit, by: str) -> Protection:
    """The key Agora already holds, to seal again under new release agents. Only for the depositing side."""
    people.require_company(db, d, by)
    s = seal().get_seal(db, d.key_seal_id) if d.key_seal_id else None
    key = seal().owner_payload(db, d.key_seal_id, s["owner_id"]) if s else None
    if key is None:
        raise Conflict("the sealed key is gone: upload the material again as a new version")
    return Protection(key_b64=base64.b64encode(key).decode())


def wipe_key(db: Session, d: IwvDeposit) -> None:
    """Forget the stored key material (replaced, or the deposit was cancelled)."""
    db.execute(delete(IwvHandover).where(IwvHandover.deposit_id == d.id))
    for a in db.execute(select(IwvAgent).where(IwvAgent.deposit_id == d.id)).scalars():
        a.envelope, a.key_fingerprint, a.approved_at = None, "", None
    if d.key_seal_id:
        s = seal().get_seal(db, d.key_seal_id)
        owner = str((s or {}).get("owner_id") or "")
        if owner.startswith("iwv:"):
            seal().delete_user_data(db, owner)
    d.key_seal_id, d.owner_envelope, d.share_ref = None, None, ""
    db.flush()


def clear_release(db: Session, d: IwvDeposit) -> None:
    """A release process stopped: approvals and handed-over pieces do not carry over to a later one."""
    db.execute(delete(IwvHandover).where(IwvHandover.deposit_id == d.id))
    for a in db.execute(select(IwvAgent).where(IwvAgent.deposit_id == d.id)).scalars():
        a.approved_at = None
    db.flush()


