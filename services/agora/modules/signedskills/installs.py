"""Skills in groups and on members' own assistants: install, update, remove, list, and telling the people in charge."""
from __future__ import annotations

import contextlib
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.models import Group, GroupMember, User
from agora.core.notify import notify

from . import service
from .models import SSInstall, SSVersion

MAX_PER_TARGET = 10


def _kind(kind: str) -> str:
    kind = "agent" if kind == "personal" else kind  # the older name of the same thing
    if kind not in ("group", "agent"):
        raise BadRequest("a skill goes into a group or onto one of your own assistants")
    return kind


def _own_agent(db: Session, user_id: str, target_id: str) -> bool:
    """My own id stands for "my own assistant", also before it is set up."""
    if target_id == user_id:
        return True
    agent = db.get(User, target_id)
    return bool(agent and agent.is_agent and agent.owner_user_id == user_id and agent.status == "active")


def _require_manage(db: Session, user_id: str, kind: str, target_id: str, install_to: bool = False) -> None:
    if kind == "group":
        groups.require_group_admin(db, target_id, user_id)
        group = db.get(Group, target_id)
        if install_to and group is not None and group.kind == "ai_room":
            raise BadRequest("AI study rooms use each person's own assistant. Add the skill to your assistant instead.")
    elif not _own_agent(db, user_id, target_id):
        raise Forbidden("not your assistant")


def _name(db: Session, kind: str, target_id: str) -> str:
    if kind == "group":
        g = db.get(Group, target_id)
        return g.name if g else "a group"
    u = db.get(User, target_id)
    return u.display_name if u and u.is_agent else "your assistant"


def targets(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Where this member may install a skill: groups they run and their own active assistants, by name."""
    admin_of = set(db.execute(select(GroupMember.group_id).where(
        GroupMember.user_id == user_id, GroupMember.role == "admin", GroupMember.left_at.is_(None))).scalars())
    out = [{"kind": "group", "id": g.id, "name": g.name} for g in groups.groups_of(db, user_id)
           if g.id in admin_of and g.kind != "ai_room"]  # rooms use each owner's assistant, not group skills
    out += [{"kind": "agent", "id": a.id, "name": a.display_name} for a in db.execute(select(User).where(
        User.owner_user_id == user_id, User.is_agent.is_(True), User.status == "active").order_by(User.created_at)).scalars()]
    return out


def install(db: Session, user_id: str, version_id: str, kind: str, target_id: str) -> dict[str, Any]:
    kind = _kind(kind)
    v = service.visible_version(db, user_id, version_id)
    _require_manage(db, user_id, kind, target_id, install_to=True)
    _require_ok(db, v)
    if db.get_bind().dialect.name == "postgresql":  # one at a time per place, so parallel installs cannot pass the limit
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"signedskills.install:{kind}:{target_id}"})
    row = db.execute(select(SSInstall).where(SSInstall.skill_id == v.skill_id, SSInstall.target_kind == kind,
                                             SSInstall.target_id == target_id)).scalar_one_or_none()
    if row is None:
        n = db.execute(select(func.count()).select_from(SSInstall).where(
            SSInstall.target_kind == kind, SSInstall.target_id == target_id)).scalar() or 0
        if n >= MAX_PER_TARGET:
            raise Conflict(f"At most {MAX_PER_TARGET} skills fit in one place. Remove one first.")
        row = SSInstall(skill_id=v.skill_id, version_id=v.id, target_kind=kind, target_id=target_id, installed_by=user_id)
        try:
            with db.begin_nested():
                db.add(row)
        except IntegrityError as exc:
            raise Conflict("This skill was just installed here by someone else.") from exc
        _passport(db, v, kind, target_id, user_id)
    elif row.version_id != v.id:
        row.version_id, row.installed_by = v.id, user_id
        _passport(db, v, kind, target_id, user_id)
    db.flush()
    return {"install_id": row.id, "version_id": v.id, "granted_scopes": [],
            "requested_scopes_ignored": v.scan.get("requested_scopes", []), "statement": service.STATEMENT}


def _require_ok(db: Session, v: SSVersion) -> None:
    check = service.verify_version(db, v)
    if not check["ok"]:
        raise Conflict(f"This skill cannot be installed. {check['why']}")
    author = db.get(User, service.skill_of(db, v).author_id)
    if author is None or author.status != "active":
        raise Conflict("This skill cannot be installed right now: its author's account is not active.")


def _passport(db: Session, v: SSVersion, kind: str, target_id: str, user_id: str) -> None:
    """An agent's passport lists the signed, tested skills it was given. Optional: works without the passport module."""
    if kind != "agent" or target_id == user_id:
        return
    with contextlib.suppress(Exception):
        from agora.modules.passport import api as passport

        with db.begin_nested():
            passport.record_test(db, passport.agent_id_for_user(db, target_id) or target_id, "signed_skill",
                                 f"{v.content['name']} v{v.version}", "installed_verified", evidence_ref=v.sha256)


def _managed(db: Session, user_id: str, install_id: str) -> SSInstall:
    row = db.get(SSInstall, install_id)
    if row is None:
        raise NotFound()
    if row.target_kind == "group" and not groups.is_member(db, row.target_id, user_id):
        raise NotFound()
    if row.target_kind == "agent" and not _own_agent(db, user_id, row.target_id):
        raise NotFound()
    _require_manage(db, user_id, row.target_kind, row.target_id)
    return row


def update(db: Session, user_id: str, install_id: str) -> dict[str, Any]:
    """Move an install to the newest published version. Never automatic: a person who manages the place decides."""
    row = _managed(db, user_id, install_id)
    newest = service.latest_published(db, row.skill_id)
    cur = db.get(SSVersion, row.version_id)
    if newest is None or newest.id == row.version_id or (cur and cur.status == "published" and newest.version < cur.version):
        raise Conflict("There is no newer version.")
    return install(db, user_id, newest.id, row.target_kind, row.target_id)


def uninstall(db: Session, user_id: str, install_id: str) -> None:
    db.delete(_managed(db, user_id, install_id))
    db.flush()


def _rows(db: Session, kind: str, target_id: str) -> list[SSInstall]:
    ids = [target_id]
    if kind == "agent":
        me = db.get(User, target_id)
        if me is not None and me.is_agent and me.owner_user_id:
            ids.append(me.owner_user_id)  # installed for "my own assistant"
    return list(db.execute(select(SSInstall).where(SSInstall.target_kind == kind, SSInstall.target_id.in_(ids))
                           .order_by(SSInstall.created_at, SSInstall.id)).scalars())


def installed_for(db: Session, kind: str, target_id: str) -> list[dict[str, Any]]:
    """The skills in force in one place: only versions that pass every check right now."""
    out, seen = [], set()
    for i in _rows(db, _kind(kind), target_id):
        v = db.get(SSVersion, i.version_id)
        if v is None or v.skill_id in seen or not service.verify_version(db, v)["ok"]:
            continue
        seen.add(v.skill_id)
        out.append({"install_id": i.id, "skill_id": v.skill_id, "version_id": v.id, "name": v.content["name"], "version": v.version,
                    "sha256": v.sha256, "instructions": v.content["instructions"], "untrusted_configuration": True,
                    "allowed_tools": [], "granted_scopes": []})
    return out


def overview(db: Session, user_id: str, kind: str | None = None, target_id: str | None = None) -> list[dict[str, Any]]:
    """Every install the member can see in one place (or in all their groups and assistants), working or not, with why
    not, and whether a newer version exists."""
    manage = {(t["kind"], t["id"]) for t in targets(db, user_id)} | {("agent", user_id)}
    if kind is None:
        places = manage | {("group", g.id) for g in groups.groups_of(db, user_id)}
    else:
        kind, target_id = _kind(kind), target_id or user_id
        if kind == "group":
            groups.require_member(db, target_id, user_id)
        elif not _own_agent(db, user_id, target_id):
            raise Forbidden("not your assistant")
        places = {(kind, target_id)}
    ids = [t for _, t in places]
    out = []
    for i in db.execute(select(SSInstall).where(SSInstall.target_id.in_(ids)).order_by(SSInstall.created_at, SSInstall.id)).scalars():
        v = db.get(SSVersion, i.version_id)
        if (i.target_kind, i.target_id) not in places or v is None:
            continue
        check, newest = service.verify_version(db, v), service.latest_published(db, i.skill_id)
        newer = newest is not None and newest.id != v.id and (newest.version > v.version or v.status != "published")
        out.append({"install_id": i.id, "skill_id": i.skill_id, "version_id": v.id, "name": v.content.get("name", ""),
                    "version": v.version, "sha256": v.sha256, "status": check["status"], "why": check["why"],
                    "update": {"version_id": newest.id, "version": newest.version, "changes": newest.content.get("changes", "")}
                    if newer and newest else None,
                    "target": {"kind": i.target_kind, "id": i.target_id, "name": _name(db, i.target_kind, i.target_id)},
                    "can_manage": (i.target_kind, i.target_id) in manage, "installed_at": i.created_at})
    return out


# ---- telling the people in charge --------------------------------------------------------------------------------------
def _in_charge(db: Session, i: SSInstall) -> list[str]:
    if i.target_kind == "group":
        return list(db.execute(select(GroupMember.user_id).join(User, User.id == GroupMember.user_id).where(
            GroupMember.group_id == i.target_id, GroupMember.role == "admin", GroupMember.left_at.is_(None),
            User.is_agent.is_(False))).scalars())
    u = db.get(User, i.target_id)
    owner = (u.owner_user_id if u.is_agent else u.id) if u else None
    return [owner] if owner else []


def _tell(db: Session, rows: list[SSInstall], kind: str, title: str, body: str, link: str) -> None:
    places: dict[str, list[str]] = {}
    for i in rows:
        for uid in _in_charge(db, i):
            places.setdefault(uid, []).append(_name(db, i.target_kind, i.target_id))
    for uid, names in places.items():
        where = ", ".join(sorted(set(names))[:3]) + (" and others" if len(set(names)) > 3 else "")
        notify(db, uid, kind, title, body.format(where=where), {"link": link})


def tell_about_withdrawal(db: Session, v: SSVersion, why: str, reason: str) -> None:
    rows = list(db.execute(select(SSInstall).where(SSInstall.version_id == v.id)).scalars())
    said = (" Reason: " + reason).replace("{", "(").replace("}", ")") if reason else ""
    _tell(db, rows, "signedskills.withdrawn", f"The skill {v.content.get('name', '')} was withdrawn",
          "It no longer works in {where}. " + why + said, "/signed-skills?tab=installed")


def tell_about_update(db: Session, v: SSVersion) -> None:
    rows = list(db.execute(select(SSInstall).where(SSInstall.skill_id == v.skill_id, SSInstall.version_id != v.id)).scalars())
    _tell(db, rows, "signedskills.update", f"A new version of {v.content.get('name', '')} is out",
          "Installed in {where}. Nothing changes until you update it.", f"/signed-skills/{v.id}")
