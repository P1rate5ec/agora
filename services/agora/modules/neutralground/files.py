"""What each group brings: the list (names and hashes, sealed) and the bytes, which go to the ground, never to the DB."""
from __future__ import annotations

import hashlib
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow

from . import runs
from .common import HEX64, audit, get_session, lock_session, require_open, seal_hash, side_of, sides_of
from .container import GroundError, safe_name
from .guards import refuse_if_paused
from .models import GroundSession, ManifestItem

log = logging.getLogger("agora.neutralground")
MAX_ITEMS = 200
MAX_GROUP_MB = 1000  # everything one group may have in one room


def _own_side(db: Session, s: GroundSession, group_id: str, user_id: str) -> str:
    side_of(db, s, user_id)
    if group_id not in sides_of(db, s, user_id):
        raise Forbidden("you can only load material for your own group")
    return group_id


def _items(db: Session, s: GroundSession, group_id: str | None = None) -> list[ManifestItem]:
    q = select(ManifestItem).where(ManifestItem.session_id == s.id).order_by(ManifestItem.created_at, ManifestItem.id)
    return list(db.execute(q.where(ManifestItem.group_id == group_id) if group_id else q).scalars())


def submit_manifest(db: Session, session_id: str, group_id: str, user_id: str, items: list[dict]) -> list[ManifestItem]:
    """Add files to the group's list. A name already on the list is replaced (its old bytes leave the room)."""
    s = get_session(db, session_id)
    _own_side(db, s, group_id, user_id)
    s = lock_session(db, s.id)
    require_open(s)
    if not items:
        raise BadRequest(f"1..{MAX_ITEMS} items per session")
    clean: dict[str, dict] = {}
    for it in items:
        name, sha = str(it.get("name", "")).strip(), str(it.get("sha256", "")).lower()
        if not name or not HEX64.fullmatch(sha):
            raise BadRequest("each item needs a name and a 64-hex sha256")
        try:
            name = safe_name(name)
        except GroundError as exc:
            raise BadRequest(str(exc)) from exc
        clean[name] = {"sha256": sha, "name_shared": bool(it.get("name_shared"))}
    have = _items(db, s)
    mine = {i.name: i for i in have if i.group_id == group_id}
    if len(have) + len(set(clean) - set(mine)) > MAX_ITEMS:
        raise BadRequest(f"1..{MAX_ITEMS} items per session")
    out = []
    for name, it in clean.items():
        row = mine.get(name)
        if row is not None and row.sha256 == it["sha256"]:
            row.name_shared = it["name_shared"]
            out.append(row)
            continue
        if row is not None:
            _unstage(db, s, row, user_id)
            db.delete(row)
        seal_id = seal_hash(db, user_id, it["sha256"], "neutralground.upload", {"session_id": s.id, "group_id": group_id})
        row = ManifestItem(session_id=s.id, group_id=group_id, user_id=user_id, name=name, seal_id=seal_id, **it)
        db.add(row)
        out.append(row)
    db.flush()
    audit(db, s.id, user_id, "manifest", {"group_id": group_id, "count": len(clean)}, group_id)
    return out


def _unstage(db: Session, s: GroundSession, row: ManifestItem, user_id: str) -> None:
    if row.staged_at is None:
        return
    runs.refuse_while_running(db, s)
    try:
        runs.runnable().unstage(s.provider_ref or "", runs.slot_of(s, row.group_id), row.name)
    except Exception as exc:
        log.error("unstage failed (%s)", type(exc).__name__)
        raise Conflict("the room did not remove the file; try again") from exc
    row.staged_at = None
    runs.outdate_proposals(db, s, user_id)


def remove_item(db: Session, session_id: str, item_id: str, user_id: str) -> GroundSession:
    """Take a file off the group's own list and out of the room."""
    s = get_session(db, session_id)
    side_of(db, s, user_id)
    row = db.get(ManifestItem, item_id)
    if row is None or row.session_id != s.id or row.group_id not in sides_of(db, s, user_id):
        raise NotFound("file not found")
    s = lock_session(db, s.id)
    require_open(s)
    db.refresh(row)
    _unstage(db, s, row, user_id)
    group_id = row.group_id
    db.delete(row)
    audit(db, s.id, user_id, "file_removed", {"group_id": group_id, "count": 1}, group_id)
    return s


def check_upload(db: Session, session_id: str, group_id: str, user_id: str) -> None:
    """The cheap checks, before the server reads a large body."""
    s = get_session(db, session_id)
    _own_side(db, s, group_id, user_id)
    refuse_if_paused(db, "execution")
    require_open(s)


def stage_input(db: Session, session_id: str, group_id: str, user_id: str, name: str, data: bytes) -> dict:
    """A member of `group_id` uploads the bytes of an item it already listed in the manifest. The bytes must hash
    to the sealed sha256; they go to the ground (read-only mount `/in/a` or `/in/b`), never into Agora's DB."""
    check_upload(db, session_id, group_id, user_id)
    s = lock_session(db, session_id)
    require_open(s)
    if not s.provider_ref:
        raise Conflict("ground not provisioned")
    sha = hashlib.sha256(data).hexdigest()
    item = db.execute(select(ManifestItem).where(
        ManifestItem.session_id == s.id, ManifestItem.group_id == group_id, ManifestItem.name == name.strip(),
        ManifestItem.sha256 == sha).with_for_update()).scalars().first()
    if item is None:
        raise BadRequest("content does not match a sealed manifest item of your group (same name and sha256)")
    ground = runs.runnable()
    runs.refuse_while_running(db, s)
    used = db.execute(select(func.coalesce(func.sum(ManifestItem.size), 0)).where(
        ManifestItem.session_id == s.id, ManifestItem.group_id == group_id, ManifestItem.staged_at.is_not(None),
        ManifestItem.id != item.id)).scalar_one()
    if used + len(data) > MAX_GROUP_MB * 1024 * 1024:
        raise BadRequest(f"your group's files in this room may be {MAX_GROUP_MB} MB together")
    try:
        info = ground.stage(s.provider_ref, runs.slot_of(s, group_id), item.name, data)
    except GroundError as exc:
        raise BadRequest(f"could not stage input: {exc}") from exc
    except Exception as exc:
        log.error("stage failed (%s)", type(exc).__name__)
        raise BadRequest("could not stage input: the room did not take the file; try again") from exc
    if item.staged_at is None:
        runs.outdate_proposals(db, s, user_id)
    item.staged_at, item.size = utcnow(), len(data)
    audit(db, s.id, user_id, "input_staged", {"group_id": group_id, "count": 1}, group_id)
    return {"slot": runs.slot_of(s, group_id), "sha256": info["sha256"], "size": info["size"]}
