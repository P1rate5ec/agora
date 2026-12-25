"""The fingerprint of an idea's text and its seal. Without the seal module the fingerprint is kept here only."""
from __future__ import annotations

import hashlib
import hmac
import secrets

from sqlalchemy.orm import Session

from agora.core import release

from .models import Idea


def sealed_value(full_text: str, salt: str) -> str:
    """What is sealed and shown: only somebody with the text AND its secret code can recompute it, so a guess of the
    text cannot be tested. The same formula as a blinded seal (seal/README.md)."""
    content = hashlib.sha256(full_text.encode()).digest()
    return hmac.new(bytes.fromhex(salt), b"agora-seal/v2|commit|" + content, hashlib.sha256).hexdigest()


def local_seal_id() -> str:
    return f"local:{secrets.token_hex(16)}"


def _seal(db: Session, owner_id: str, value: str, salt: str) -> str:
    if not release.is_running("seal"):
        return local_seal_id()
    try:
        from agora.modules.seal import api as seal
    except ImportError:
        return local_seal_id()
    args = (db, owner_id, value, "ideamarket.idea", {"module": "ideamarket"})
    try:
        return str(seal.seal_hash(*args, commit_alg=seal.COMMIT_SALTED, salt=salt)["seal_id"])
    except seal.KeyUnavailable:  # no seal key on this server: the code stays here only (`detail` gives it to the owner)
        return str(seal.seal_hash(*args, commit_alg=seal.COMMIT_SALTED)["seal_id"])


def public_fingerprint(idea: Idea) -> str:
    """The sealed value if it may be shown and signed; "" for an old idea that was sealed without a secret code."""
    return idea.sha256 if idea.salt_enc else ""
