"""Datasets a group keeps for analyses. Only admins of the group add, change or remove them. Other people see the
title and description of datasets the group chose to list, never file names, sizes or contents."""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import groups_of, membership
from agora.core.models import Group

from . import store
from .common import clean_text, is_public, iso, limit_rate, require_human_user
from .models import AnalysisDataset

MAX_PER_GROUP = 50
MAX_FILES = 50
LIST_LIMIT = 100


def _require_admin(db: Session, group_id: str, user_id: str) -> None:
    m = membership(db, group_id, user_id)
    if m is None:
        raise NotFound("dataset not found")
    if m.role != "admin":
        raise Forbidden("group admins only")
    require_human_user(db, user_id)


def _locked(db: Session, dataset_id: str, user_id: str) -> AnalysisDataset:
    d = db.execute(select(AnalysisDataset).where(AnalysisDataset.id == dataset_id).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    if d is None:
        raise NotFound("dataset not found")
    _require_admin(db, d.owner_group_id, user_id)
    return d


def create(db: Session, user_id: str, group_id: str, title: str, description: str, listed: bool) -> AnalysisDataset:
    _require_admin(db, group_id, user_id)
    g = db.get(Group, group_id)
    if g is None or g.status != "open":
        raise Conflict("this group is archived")
    have = len(db.execute(select(AnalysisDataset.id).where(AnalysisDataset.owner_group_id == group_id)).all())
    if have >= MAX_PER_GROUP:
        raise Conflict(f"at most {MAX_PER_GROUP} datasets for each group")
    d = AnalysisDataset(owner_group_id=group_id, title=clean_text(title, 200, "the title"), listed=listed,
                        description=clean_text(description, 4000, "the description", required=False),
                        created_by=user_id, files=[])
    db.add(d)
    db.flush()
    return d


def update(db: Session, dataset_id: str, user_id: str, title: str, description: str, listed: bool) -> AnalysisDataset:
    d = _locked(db, dataset_id, user_id)
    d.title = clean_text(title, 200, "the title")
    d.description = clean_text(description, 4000, "the description", required=False)
    d.listed = listed
    db.flush()
    return d


def add_file(db: Session, dataset_id: str, user_id: str, name: str, data: bytes) -> AnalysisDataset:
    d = _locked(db, dataset_id, user_id)
    if not data:
        raise BadRequest("the file is empty")
    others = [f for f in d.files if f["name"].casefold() != name.casefold()]
    if len(others) >= MAX_FILES:
        raise BadRequest(f"at most {MAX_FILES} files in a dataset")
    if sum(f["size"] for f in others) + len(data) > store.MAX_DATA_MB * 1024 * 1024:
        raise BadRequest(f"a dataset can hold at most {store.MAX_DATA_MB} MB")
    limit_rate(db, user_id, "dataset_file", 300)
    try:
        info = store.save_dataset_file(d.owner_group_id, d.id, name, data)
    except store.StoreError as exc:
        raise BadRequest(str(exc)) from exc
    d.files = sorted([*others, info], key=lambda f: f["name"])
    db.flush()
    return d


def remove_file(db: Session, dataset_id: str, user_id: str, name: str) -> AnalysisDataset:
    d = _locked(db, dataset_id, user_id)
    if name not in [f["name"] for f in d.files]:
        raise NotFound("file not found")
    store.delete_dataset_file(d.owner_group_id, d.id, name)
    d.files = [f for f in d.files if f["name"] != name]
    db.flush()
    return d


def delete(db: Session, dataset_id: str, user_id: str) -> None:
    d = _locked(db, dataset_id, user_id)
    store.delete_dataset(d.owner_group_id, d.id)
    db.delete(d)
    db.flush()


def to_dict(d: AnalysisDataset, g: Group | None, member: bool, admin: bool) -> dict:
    out = {"dataset_id": d.id, "owner_group_id": d.owner_group_id, "title": d.title, "description": d.description,
           "group_name": g.name if g else None, "listed": d.listed, "mine": member, "can_edit": admin,
           "ready": bool(d.files)}
    if admin:
        out |= {"files": d.files, "created_at": iso(d.created_at)}
    return out


def view(db: Session, d: AnalysisDataset, user_id: str) -> dict:
    m = membership(db, d.owner_group_id, user_id)
    return to_dict(d, db.get(Group, d.owner_group_id), m is not None, m is not None and m.role == "admin")


def list_for(db: Session, user_id: str, group_id: str | None = None) -> list[dict]:
    """Datasets of the caller's own groups, plus those that open public groups list. With `group_id`: that group's
    (for a private group somebody shared with you: only the listed ones)."""
    mine = {g.id for g in groups_of(db, user_id)}
    q = select(AnalysisDataset, Group).join(Group, Group.id == AnalysisDataset.owner_group_id).where(
        Group.status == "open", or_(AnalysisDataset.owner_group_id.in_(mine), AnalysisDataset.listed.is_(True)))
    if group_id:
        q = q.where(AnalysisDataset.owner_group_id == group_id)
    out = []
    for d, g in db.execute(q.order_by(AnalysisDataset.created_at.desc()).limit(LIST_LIMIT * 5)):
        if g.id in mine or group_id or is_public(g):
            m = membership(db, g.id, user_id) if g.id in mine else None
            out.append(to_dict(d, g, m is not None, m is not None and m.role == "admin"))
    return out[:LIST_LIMIT]


def titles(db: Session, refs: set[str]) -> dict[str, str]:
    if not refs:
        return {}
    return {d.id: d.title for d in db.scalars(select(AnalysisDataset).where(AnalysisDataset.id.in_(refs)))}
