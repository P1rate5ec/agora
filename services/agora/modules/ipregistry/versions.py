"""Versions of an item: each new file gets its own fingerprint and timestamp; earlier ones stay."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict

from . import optional
from .models import IPRecord, IPTitle, IPVersion

MAX_VERSIONS = 500


def rows(db: Session, item_id: str) -> list[IPVersion]:
    return list(db.execute(select(IPVersion).where(IPVersion.item_id == item_id).order_by(IPVersion.version)).scalars())


def first(db: Session, item: IPRecord | IPTitle, created_by: str | None) -> None:
    db.add(IPVersion(item_id=item.id, version=1, sha256=item.sha256, seal_id=item.seal_id, created_by=created_by,
                     created_at=item.created_at))
    db.flush()


def add(db: Session, item: IPRecord | IPTitle, sha256: str, note: str, actor_id: str, seal_kind: str) -> IPVersion:
    """Caller holds the item's row lock."""
    have = rows(db, item.id)
    if not have:  # an item from before versions existed
        first(db, item, item.owner_id if isinstance(item, IPRecord) else item.created_by)
        have = rows(db, item.id)
    if len(have) >= MAX_VERSIONS:
        raise Conflict("this item has too many versions; register a new one")
    if have[-1].sha256 == sha256:
        raise ValueError("this is the same file as the newest version")
    v = IPVersion(item_id=item.id, version=have[-1].version + 1, sha256=sha256, note=note.strip()[:1000], created_by=actor_id)
    v.seal_id = optional.seal_hash(db, actor_id, sha256, seal_kind, {"ipregistry_item_id": item.id, "version": v.version})
    db.add(v)
    item.sha256, item.seal_id = sha256, v.seal_id
    db.flush()
    return v


def as_list(db: Session, item: IPRecord | IPTitle) -> list[dict]:
    have = rows(db, item.id)
    if not have:
        return [{"version": 1, "sha256": item.sha256, "seal_id": item.seal_id, "note": "", "at": item.created_at.isoformat()}]
    return [{"version": v.version, "sha256": v.sha256, "seal_id": v.seal_id, "note": v.note, "at": v.created_at.isoformat()}
            for v in have]


def items_with_hash(db: Session, sha256: str) -> set[str]:
    return set(db.execute(select(IPVersion.item_id).where(IPVersion.sha256 == sha256)).scalars())
