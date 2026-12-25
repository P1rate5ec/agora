"""Keyed tags and sealing, so a copy of the database alone says nothing about what a group works on.

The group's browser (or `client.py`) sends SHA-256 hashes of words and word pairs. Those are guessable by dictionary,
so Agora stores only HMAC-SHA256 tags of them under a random key that is itself sealed with `AGORA_SECRETS_KEY`
(`agora.core.crypto`), which is not in the database. Someone running the Agora server, or holding both the database and
that secret, can still test guesses. Rows written before this (scheme 1) are converted by `rekey_legacy`: the tags are
HMACs of exactly what was stored before, so nothing has to be submitted again.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from typing import Any

from cryptography.fernet import InvalidToken
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.crypto import is_sealed, open_secret, seal_secret

from .models import RadarAlert, RadarFingerprint, RadarKey

_KEY_NAME = "tags"


def _open(stored: str | None) -> str | None:
    """None when it cannot be read any more: `AGORA_SECRETS_KEY` was changed since it was sealed."""
    try:
        return open_secret(stored)
    except (InvalidToken, ValueError):
        return None


def _load(db: Session) -> tuple[tuple[str, bytes] | None, int]:
    """(the newest tagging key that can still be opened, how many there are)."""
    rows = db.execute(select(RadarKey).order_by(RadarKey.created_at.desc(), RadarKey.name.desc())).scalars().all()
    for row in rows:
        value = _open(row.sealed)
        if value:
            return (row.name, bytes.fromhex(value)), len(rows)
    return None, len(rows)


def usable_key_name(db: Session) -> str | None:
    """Drafts tagged under another key cannot be compared any more: their group is asked to add them again."""
    found, _ = _load(db)
    return found[0] if found else None


def tag_key(db: Session) -> tuple[str, bytes]:
    """(name, key). When the server's secret was changed, a new key is made; the old one stays, so that putting the old
    secret back also brings the old drafts back."""
    found, count = _load(db)
    if found is not None:
        return found
    fresh, name = secrets.token_bytes(32), _KEY_NAME if not count else f"{_KEY_NAME}-{count + 1}"
    try:
        with db.begin_nested():
            db.add(RadarKey(name=name, sealed=seal_secret(fresh.hex())))
    except IntegrityError:  # another process made it first
        found, _ = _load(db)
        if found is None:
            raise
        return found
    return name, fresh


def tag(key: bytes, value: str) -> str:
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def tags(key: bytes, values: Any) -> list[str]:
    return sorted({tag(key, v) for v in values})


def seal_json(value: Any) -> str:
    return seal_secret(json.dumps(value, ensure_ascii=False))


def open_json(stored: str | None, default: Any) -> Any:
    if not stored:
        return default
    try:
        return json.loads(_open(stored) or "")
    except ValueError:
        return default


def seal_paper(paper: dict) -> dict:
    return {"sealed": seal_json(paper)}


def open_paper(stored: dict | None) -> dict:
    if stored and "sealed" in stored:
        return open_json(stored["sealed"], {})
    return dict(stored or {})  # written before sealing


def is_unreadable(stored: dict | None) -> bool:
    return bool(stored and "sealed" in stored) and _open(stored["sealed"]) is None


def open_label(stored: str | None) -> str:
    return _open(stored or "") or ""


def rekey_legacy(db: Session, limit: int = 500) -> int:
    """Convert rows written before keyed tags (idempotent; a row is converted once). Returns rows converted."""
    rows = list(db.execute(select(RadarFingerprint).where(RadarFingerprint.scheme == 1).limit(limit)
                           .with_for_update()).scalars())
    if not rows:
        return 0
    name, key = tag_key(db)
    for fp in rows:
        fp.keyword_hashes = tags(key, fp.keyword_hashes or [])
        fp.phrase_hashes = tags(key, fp.phrase_hashes or [])
        fp.vector = None  # an embedding of public wording can be inverted by dictionary: not kept
        if fp.label and not is_sealed(fp.label):
            fp.label = seal_secret(fp.label)
        fp.scheme, fp.key_name = 2, name
    for a in db.execute(select(RadarAlert).where(RadarAlert.fingerprint_id.in_([f.id for f in rows]))).scalars():
        if "sealed" not in (a.paper or {}):
            a.paper = seal_paper(a.paper or {})
            a.paper_key = tag(key, a.paper_key)
    db.flush()
    return len(rows)
