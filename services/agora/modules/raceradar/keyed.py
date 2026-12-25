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

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.crypto import is_sealed, open_secret, seal_secret

from .models import RadarAlert, RadarFingerprint, RadarKey

_KEY_NAME = "tags"


def _load(db: Session) -> bytes | None:
    stored = db.execute(select(RadarKey.sealed).where(RadarKey.name == _KEY_NAME)).scalar_one_or_none()
    return None if stored is None else bytes.fromhex(open_secret(stored) or "")


def tag_key(db: Session) -> bytes:
    key = _load(db)
    if key is not None:
        return key
    fresh = secrets.token_bytes(32)
    try:
        with db.begin_nested():
            db.add(RadarKey(name=_KEY_NAME, sealed=seal_secret(fresh.hex())))
    except IntegrityError:  # another process made it first
        stored = _load(db)
        if stored is None:
            raise
        return stored
    return fresh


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
        return json.loads(open_secret(stored) or "")
    except ValueError:
        return default


def seal_paper(paper: dict) -> dict:
    return {"sealed": seal_json(paper)}


def open_paper(stored: dict | None) -> dict:
    if stored and "sealed" in stored:
        return open_json(stored["sealed"], {})
    return dict(stored or {})  # written before sealing


def open_label(stored: str | None) -> str:
    return open_secret(stored or "") or ""


def rekey_legacy(db: Session, limit: int = 500) -> int:
    """Convert rows written before keyed tags (idempotent; a row is converted once). Returns rows converted."""
    rows = list(db.execute(select(RadarFingerprint).where(RadarFingerprint.scheme == 1).limit(limit)
                           .with_for_update()).scalars())
    if not rows:
        return 0
    key = tag_key(db)
    for fp in rows:
        fp.keyword_hashes = tags(key, fp.keyword_hashes or [])
        fp.phrase_hashes = tags(key, fp.phrase_hashes or [])
        fp.vector = None  # an embedding of public wording can be inverted by dictionary: not kept
        if fp.label and not is_sealed(fp.label):
            fp.label = seal_secret(fp.label)
        fp.scheme = 2
    for a in db.execute(select(RadarAlert).where(RadarAlert.fingerprint_id.in_([f.id for f in rows]))).scalars():
        if "sealed" not in (a.paper or {}):
            a.paper = seal_paper(a.paper or {})
            a.paper_key = tag(key, a.paper_key)
    db.flush()
    return len(rows)
