"""A member's signing keys: one current key, and the earlier ones their older signatures refer to."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import crypto
from .models import SSKey, SSSignature, SSSkill, SSVersion

LINK = "/signed-skills?tab=key"


def current(db: Session, user_id: str) -> SSKey | None:
    return db.execute(select(SSKey).where(SSKey.user_id == user_id, SSKey.retired_at.is_(None))).scalar_one_or_none()


def history(db: Session, user_id: str) -> list[SSKey]:
    return list(db.execute(select(SSKey).where(SSKey.user_id == user_id).order_by(SSKey.created_at.desc(), SSKey.id)).scalars())


def view(k: SSKey) -> dict[str, Any]:
    return {"key_id": crypto.key_id(k.public_key), "public_key": k.public_key, "created_at": k.created_at,
            "retired_at": k.retired_at, "retired_reason": k.retired_reason}


def register(db: Session, user_id: str, public_key: str, proof: str) -> tuple[SSKey, bool]:
    """Make `public_key` the member's current key; an earlier current key is retired as "replaced" (what it signed
    stays valid). `proof` is a signature by the new key over `crypto.key_proof_message`. -> (key, replaced)"""
    if not crypto.valid_public_key(public_key):
        raise BadRequest("That is not a usable signing key.")
    if not crypto.verify_bytes(public_key, proof, crypto.key_proof_message(user_id, public_key)):
        raise BadRequest("The key could not be checked: it was not signed by the key itself.")
    cur = current(db, user_id)
    if cur is not None and cur.public_key == public_key:
        return cur, False
    used = db.execute(select(SSKey).where(SSKey.public_key == public_key)).scalar_one_or_none()
    if used is not None:
        raise Conflict("That key was used before. Make a new one.")
    if cur is not None:
        cur.retired_at, cur.retired_reason = utcnow(), "replaced"
        db.flush()
    row = SSKey(user_id=user_id, public_key=public_key)
    try:
        with db.begin_nested():
            db.add(row)
    except IntegrityError as exc:  # two devices at once: exactly one key becomes current
        raise Conflict("Your key was just changed on another device. Reload and look again.") from exc
    _tell(db, user_id, "Your skill signing key was replaced" if cur else "Your skill signing key was added")
    return row, cur is not None


def retire(db: Session, user_id: str, compromised: bool) -> SSKey:
    """Stop using the current key. `compromised`: someone else may have it, so nothing it signed counts any more
    (the caller withdraws the member's skills signed with it)."""
    k = current(db, user_id)
    if k is None:
        raise NotFound("you have no signing key in use")
    k.retired_at, k.retired_reason = utcnow(), "compromised" if compromised else "stopped"
    db.flush()
    _tell(db, user_id, "Your skill signing key was reported as stolen" if compromised else "Your skill signing key was retired")
    return k


def mark_compromised(db: Session, user_id: str, key_id: str) -> SSKey:
    """The same for an earlier key, found by its short id."""
    for k in history(db, user_id):
        if crypto.key_id(k.public_key) == key_id:
            if k.retired_at is None:
                return retire(db, user_id, True)
            k.retired_reason = "compromised"
            db.flush()
            _tell(db, user_id, "An earlier skill signing key was reported as stolen")
            return k
    raise NotFound("key not found")


def signature_counts(db: Session, s: SSSignature, skill: SSSkill, v: SSVersion) -> bool:
    """A member's signature: made by a key that is theirs and not reported stolen, over exactly this version."""
    k = db.get(SSKey, s.key_id) if s.key_id else None
    if k is None or k.user_id != s.signer_id or k.public_key != s.public_key or k.retired_reason == "compromised":
        return False
    st = crypto.statement(s.kind, skill_id=skill.id, name=v.content.get("name", ""), version=v.version,
                          author_id=skill.author_id, signer_id=s.signer_id, sha256=v.sha256)
    return crypto.verify_bytes(s.public_key, s.signature, crypto.signature_message(st))


def _tell(db: Session, user_id: str, title: str) -> None:
    notify(db, user_id, "security.skill_key_changed", title,
           "If this was not you, report the key as stolen on your signing key page.", {"link": LINK})
