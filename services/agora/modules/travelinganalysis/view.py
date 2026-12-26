"""What each side sees. Until the data owner releases a result the requester learns nothing about runs: not that one
happened, when, how many, whether it was blocked, or how many cells were hidden."""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.errors import NotFound
from agora.core.groups import groups_of, membership
from agora.core.models import Group, User

from . import datasets, store
from .common import admins, is_public, iso
from .models import AnalysisAudit, AnalysisPackage, AnalysisResult

LIST_LIMIT = 100


def role_of(db: Session, p: AnalysisPackage, user_id: str) -> str:
    """"requester" wins when somebody is both: joining the data owner's group later must not show them the rows."""
    if user_id == p.requester_id:
        return "requester"
    if membership(db, p.owner_group_id, user_id) is not None:
        return "owner"
    raise NotFound("this request was not found")


def results_of(db: Session, p: AnalysisPackage) -> list[AnalysisResult]:
    return list(db.execute(select(AnalysisResult).where(AnalysisResult.package_id == p.id)
                           .order_by(AnalysisResult.created_at, AnalysisResult.id)).scalars())


def result_dict(res: AnalysisResult, viewer_role: str, admin: bool = True) -> dict:
    visible = res.status == "released" or (viewer_role == "owner" and admin)
    out = {"result_id": res.id, "status": res.status, "columns": res.columns, "rows": res.rows if visible else None,
           "suppressed_cells": res.suppressed_cells if visible else 0,
           "violations": res.violations if viewer_role == "owner" else [],
           "sha256": res.sha256, "seal_id": res.seal_id, "decided_at": iso(res.decided_at)}
    if viewer_role == "owner" and admin:
        ev = res.run_evidence or {}
        out |= {"ran_at": iso(res.created_at), "error": ev.get("error"),
                "evidence": {k: ev[k] for k in ("runner", "network", "data_files", "duration_ms", "ground_destroyed",
                                                "attested") if k in ev}}
    return out


def _waiting_for(p: AnalysisPackage) -> tuple[str | None, str | None]:
    """(who has to do something, what)."""
    if p.status == "submitted":
        return ("owner", "review") if p.code_files else ("requester", "upload")
    if p.status == "approved":
        return "owner", "run"
    if p.status == "ran":
        return "owner", "release"
    return None, None


def package_dict(db: Session, p: AnalysisPackage, viewer_role: str, user_id: str | None = None) -> dict:
    from .service import max_releases, releases_so_far

    owner = viewer_role == "owner"
    is_admin = owner and (user_id is None or user_id in admins(db, p.owner_group_id))
    waiting, step = _waiting_for(p)
    status = p.status
    if not owner and status == "ran":  # that it ran is between the data owner and the machine
        status, step = "approved", "run"
    results = [r for r in results_of(db, p) if owner or r.status == "released"]
    g, who = db.get(Group, p.owner_group_id), db.get(User, p.requester_id)
    named = g is not None and (owner or is_public(g) or p.reviewed_at is not None)
    out = {
        "package_id": p.id, "requester_id": p.requester_id, "owner_group_id": p.owner_group_id, "title": p.title,
        "description": p.description, "data_ref": p.data_ref,
        "requester_name": who.display_name if who and who.status != "deleted" else "Deleted member",
        "owner_group_name": g.name if g and named else None,
        "dataset_title": datasets.titles(db, {p.data_ref}).get(p.data_ref),
        "code_sha256": p.code_sha256, "code_files": p.code_files or [], "manifest": p.manifest, "seal_id": p.seal_id,
        "status": status, "min_count": p.min_count, "review_note": p.review_note, "reviewed_at": iso(p.reviewed_at),
        "created_at": iso(p.created_at), "expires_at": iso(p.expires_at) if owner or status != "approved" else None,  # a moving date would show a run
        "results": [result_dict(r, viewer_role, is_admin) for r in results], "viewer_role": viewer_role,
        "archive_uploaded": store.has_archive(p.id), "waiting_for": waiting, "next_step": step,
        "can_act": is_admin or not owner,
        "your_turn": waiting == viewer_role and (is_admin or not owner),
    }
    if is_admin:
        out |= {"earlier_releases": releases_so_far(db, p), "max_releases": max_releases()}
    return out


def list_for(db: Session, user_id: str) -> list[dict]:
    """Newest first (at most 100). A data owner sees a request once its code has arrived."""
    gids = {g.id for g in groups_of(db, user_id)}
    rows = db.execute(select(AnalysisPackage).where(or_(
        AnalysisPackage.requester_id == user_id, AnalysisPackage.owner_group_id.in_(gids)))
        .order_by(AnalysisPackage.created_at.desc(), AnalysisPackage.id).limit(LIST_LIMIT)).scalars().all()
    names = {g.id: g for g in db.scalars(select(Group).where(Group.id.in_({p.owner_group_id for p in rows})))}
    titles = datasets.titles(db, {p.data_ref for p in rows})
    people = {u.id: u for u in db.scalars(select(User).where(User.id.in_({p.requester_id for p in rows})))}
    admin_of = {g for g in gids if user_id in admins(db, g)}
    out = []
    for p in rows:
        owner = p.requester_id != user_id
        waiting, step = _waiting_for(p)
        if owner and p.status == "submitted" and not p.code_files:
            continue
        g, who = names.get(p.owner_group_id), people.get(p.requester_id)
        named = g is not None and (owner or is_public(g) or p.reviewed_at is not None)
        role = "owner" if owner else "requester"
        hide = not owner and p.status == "ran"
        out.append({"package_id": p.id, "title": p.title, "status": "approved" if hide else p.status,
                    "owner_group_id": p.owner_group_id, "owner_group_name": g.name if g and named else None,
                    "requester_name": who.display_name if who and who.status != "deleted" else "Deleted member",
                    "dataset_title": titles.get(p.data_ref), "viewer_role": role, "waiting_for": waiting,
                    "next_step": "run" if hide else step, "created_at": iso(p.created_at),
                    "your_turn": waiting == role and (not owner or p.owner_group_id in admin_of)})
    return out


def audit_view(db: Session, p: AnalysisPackage, role: str, user_id: str) -> list[dict]:
    rows = db.execute(select(AnalysisAudit).where(AnalysisAudit.package_id == p.id)
                      .order_by(AnalysisAudit.created_at, AnalysisAudit.id)).scalars().all()
    out = []
    for a in rows:
        if role != "owner" and a.action == "ran":
            continue
        by = ("agora" if a.actor_id == "system" else "you" if a.actor_id == user_id
              else "requester" if a.actor_id == p.requester_id else "owner")
        out.append({"by": by, "action": a.action, "data": a.data if role == "owner" else {}, "at": iso(a.created_at)})
    return out
