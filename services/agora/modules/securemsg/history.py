"""The append-only history of a member's devices. Each entry carries the hash of the one before it, so a contact who
kept the last hash notices any rewriting; approvals carry the approving device's signature."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from .models import SecuremsgDevice, SecuremsgKeyEvent
from .protocol import canonical

PAGE = 200


def entry_hash(entry: dict[str, Any]) -> str:
    return hashlib.sha256(canonical({k: v for k, v in entry.items() if k != "hash"})).hexdigest()


def head(db: Session, user_id: str) -> tuple[int, str]:
    row = db.execute(select(SecuremsgKeyEvent.seq, SecuremsgKeyEvent.hash).where(
        SecuremsgKeyEvent.user_id == user_id).order_by(SecuremsgKeyEvent.seq.desc()).limit(1)).first()
    return (row[0], row[1]) if row else (0, "")


def append(db: Session, dev: SecuremsgDevice, event: str, by: SecuremsgDevice | None = None, statement: str | None = None,
           signature: Any = None, now: datetime | None = None) -> None:
    """The caller holds the member's device lock (devices.py), so sequence numbers never collide."""
    seq, prev = head(db, dev.user_id)
    entry = {"user_id": dev.user_id, "seq": seq + 1, "event": event, "device_id": dev.id, "suite": dev.suite,
             "fingerprint": dev.fingerprint, "at": int((now or utcnow()).timestamp()),
             "by_device_id": by.id if by else None, "by_fingerprint": by.fingerprint if by else None,
             "statement": statement, "signature": signature, "prev": prev}
    entry["hash"] = entry_hash(entry)
    db.add(SecuremsgKeyEvent(user_id=dev.user_id, seq=seq + 1, entry=entry, hash=entry["hash"]))
    db.flush()


def entries(db: Session, user_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
    return list(db.scalars(select(SecuremsgKeyEvent.entry).where(
        SecuremsgKeyEvent.user_id == user_id, SecuremsgKeyEvent.seq > after_seq).order_by(
        SecuremsgKeyEvent.seq).limit(PAGE)))
