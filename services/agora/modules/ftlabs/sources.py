"""Data to train on: what it is, who gave permission, and the file itself (only on the training host, never in the
database). Permission belongs to one engagement and one training place, and can be withdrawn at any time."""
from __future__ import annotations

import hashlib

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import get_group, is_member, require_member
from agora.core.ids import utcnow

from . import jobs, training
from .common import OPEN, is_group_admin, lock, record, require_open, sync_status, tell_group, tell_staff
from .models import DataSource, Engagement
from .service import remove_files

DESCRIPTOR_KEYS = {"name", "kind", "format", "size", "records", "location", "collected", "contains_personal_data",
                   "notes"}
LICENCES = ("own-work", "cc-by-4.0", "cc-by-nc-4.0", "cc0", "mit", "apache-2.0", "proprietary-licensed", "other")
NEEDS_NOTE = ("proprietary-licensed", "other")
MAX_SOURCES = 50
MAX_FILE_BYTES = 10 * 1024 * 1024  # larger files are placed on the training computer by the lab team


def _consent(p: Principal, e: Engagement, basis: str) -> dict:
    if not basis.strip():
        raise BadRequest("Say who gave permission to train on this data (a consent / rights basis is required).")
    return {"by": p.user_id, "basis": basis.strip()[:500], "at": utcnow().isoformat(),
            "training_location": e.training_location}


def add_source(db: Session, p: Principal, e: Engagement, descriptor: dict, licence: str, consent_basis: str,
               sha256: str | None = None, licence_note: str = "") -> DataSource:
    require_member(db, e.group_id, p.user_id)
    e = lock(db, e)
    require_open(e)
    if e.status == "accepted":
        raise Conflict("The model is already accepted, so no more data can be added.")
    bad = set(descriptor) - DESCRIPTOR_KEYS
    if bad:
        raise BadRequest(f"descriptors only; unknown keys {', '.join(sorted(map(str, bad)))} (never paste the data itself)")
    if not str(descriptor.get("name") or "").strip():
        raise BadRequest("Give the data a name.")
    if licence not in LICENCES:
        raise BadRequest(f"licence must be one of {', '.join(LICENCES)}")
    if licence in NEEDS_NOTE and not licence_note.strip():
        raise BadRequest("Say in a sentence what the licence allows.")
    if db.scalar(select(func.count()).select_from(DataSource).where(DataSource.engagement_id == e.id)) >= MAX_SOURCES:
        raise Conflict(f"An engagement can have {MAX_SOURCES} data sources.")
    src = DataSource(engagement_id=e.id, descriptor={k: str(v)[:500] for k, v in descriptor.items()}, licence=licence,
                     licence_note=licence_note.strip()[:1000], consent=_consent(p, e, consent_basis),
                     sha256=(sha256 or "").lower() or None, added_by=p.user_id, confirmed_by=p.user_id)
    db.add(src)
    db.flush()
    record(db, e, "source_added", p.user_id, src.descriptor["name"])
    tell_staff(db, e, "data", "A data source was registered", src.descriptor["name"], skip=p.user_id)
    return src


def get_source(db: Session, e: Engagement, sid: str) -> DataSource:
    s = db.get(DataSource, sid)
    if s is None or s.engagement_id != e.id:
        raise NotFound("data source not found")
    return s


def why_unusable(e: Engagement, s: DataSource) -> str:
    """"" when a training run may use it now, else "withdrawn" | "needs_confirm"."""
    if s.status == "withdrawn":
        return "withdrawn"
    if s.status != "active" or s.consent.get("training_location", e.training_location) != e.training_location:
        return "needs_confirm"  # the plan moved the training elsewhere, or the person who vouched has left
    return ""


def usable(db: Session, e: Engagement) -> list[DataSource]:
    rows = db.scalars(select(DataSource).where(DataSource.engagement_id == e.id).order_by(DataSource.created_at))
    return [s for s in rows if not why_unusable(e, s)]


def confirm(db: Session, p: Principal, e: Engagement, sid: str, consent_basis: str) -> DataSource:
    """A current member vouches for the permission again."""
    require_member(db, e.group_id, p.user_id)
    e = lock(db, e)
    require_open(e)
    s = get_source(db, e, sid)
    if s.status == "withdrawn":
        raise Conflict("Permission was withdrawn. Register the data again if you have a new permission.")
    s.consent, s.confirmed_by, s.status = _consent(p, e, consent_basis), p.user_id, "active"
    db.flush()
    record(db, e, "source_confirmed", p.user_id, s.descriptor.get("name", ""))
    return s


def withdraw(db: Session, p: Principal, sid: str) -> DataSource:
    """By the person who registered or confirmed it (also after leaving the group) or a group admin. Stops training
    that uses it, removes the file and every not yet handed-over model that was trained on it."""
    s = db.get(DataSource, sid)
    e = db.get(Engagement, s.engagement_id) if s else None
    own = s is not None and p.user_id in (s.added_by, s.confirmed_by)
    if s is None or e is None or not (own or is_member(db, e.group_id, p.user_id)):
        raise NotFound("data source not found")
    if not own and not is_group_admin(db, e.group_id, p.user_id):
        raise Forbidden("Only the person who registered it or a group admin can withdraw permission.")
    e = lock(db, e)
    if s.status == "withdrawn":
        return s
    s.status, s.withdrawn_at = "withdrawn", utcnow()
    s.stored_bytes = 0
    removed = jobs.on_source_withdrawn(db, e, s.id) if e.status in OPEN else []
    if removed and e.status == "accepted" and e.accepted_job_id in removed:
        e.status, e.accepted_job_id, e.accepted_sha256, e.accepted_by, e.accepted_at = "agreed", None, None, None, None
    sync_status(db, e)
    db.flush()
    remove_files(db, e, source_id=s.id, job_ids=removed)
    name = s.descriptor.get("name", "")
    record(db, e, "source_withdrawn", p.user_id, name)
    body = f"{name}. " + ("The model was already handed over: stop using it unless you have another permission."
                          if e.status == "handed_over" else "Training on it stopped and models made from it were removed.")
    tell_group(db, e, "data", "Permission for a data source was withdrawn", body, skip=p.user_id)
    tell_staff(db, e, "data", "Permission for a data source was withdrawn", body, skip=p.user_id)
    return s


def store_file(db: Session, p: Principal, e: Engagement, sid: str, data: bytes) -> DataSource:
    """The group puts the file of one source on the training computer. It must match the registered fingerprint."""
    require_member(db, e.group_id, p.user_id)
    e = lock(db, e)
    require_open(e)
    s = get_source(db, e, sid)
    backend = training.get_backend()
    if backend.practice:
        raise Conflict("Practice mode: no data file is needed, and none is stored.")
    if why_unusable(e, s):
        raise Conflict("Confirm the permission for this data first.")
    if e.training_location != "agora_managed":
        raise Conflict("The plan keeps the data on your own workspace, so Agora does not take the file.")
    if not data or len(data) > MAX_FILE_BYTES:
        raise BadRequest("The file is empty or too large to send here. The lab team can place large files for you.")
    try:
        lines = [ln for ln in data.decode("utf-8").splitlines() if ln.strip()]
    except UnicodeDecodeError as exc:
        raise BadRequest("The file must be plain text (UTF-8), one example per line.") from exc
    digest = hashlib.sha256(data).hexdigest()
    if s.sha256 and s.sha256 != digest:
        raise Conflict("This is not the file you registered: its fingerprint is different.")
    s.sha256, s.stored_bytes = digest, len(data)
    s.descriptor = {**s.descriptor, "records": str(len(lines))}
    backend.data.put(e.id, s.id, data)  # type: ignore[attr-defined]
    db.flush()
    record(db, e, "file_stored", p.user_id, s.descriptor.get("name", ""))
    return s


def file_ready(e: Engagement, s: DataSource) -> bool | None:
    """Whether the file is on the training computer; None in practice mode (no file is needed)."""
    backend = training.get_backend()
    if backend.practice:
        return None
    return bool(s.sha256) and backend.data.exists(e.id, s.id)  # type: ignore[attr-defined]


def mine(db: Session, user_id: str) -> list[dict]:
    """Every source the member registered or vouched for, also in groups they left (so they can still withdraw)."""
    rows = db.scalars(select(DataSource).where(or_(DataSource.added_by == user_id, DataSource.confirmed_by == user_id))
                      .order_by(DataSource.created_at.desc()))
    out = []
    for s in rows:
        e = db.get(Engagement, s.engagement_id)
        if e is not None:
            out.append({"id": s.id, "name": s.descriptor.get("name", ""), "status": s.status,
                        "group_name": get_group(db, e.group_id).name, "engagement_status": e.status})
    return out


def on_person_left(db: Session, user_id: str, group_id: str | None = None) -> None:
    """The person who vouched for the data left the group or Agora: someone else must confirm before it is used again."""
    q = select(DataSource, Engagement).join(Engagement, Engagement.id == DataSource.engagement_id).where(
        DataSource.confirmed_by == user_id, DataSource.status == "active", Engagement.status.in_(OPEN))
    if group_id is not None:
        q = q.where(Engagement.group_id == group_id)
    touched: dict[str, Engagement] = {}
    for s, e in db.execute(q).all():
        s.status = "needs_confirm"
        touched[e.id] = e
    db.flush()
    for e in touched.values():
        record(db, e, "source_unconfirmed")
        tell_group(db, e, "data", "Confirm the permission for your training data",
                   "The person who registered it left the group. A current member has to confirm it before it is used again.",
                   skip=user_id)
