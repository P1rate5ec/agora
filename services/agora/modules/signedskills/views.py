"""What members see of a skill version. People appear by name; ids travel only for links and actions."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core.models import User

from . import crypto, keys, service
from .models import SSInstall, SSRevocation, SSSignature, SSSkill, SSVersion
from .revocations import CODES

UNKNOWN = "A member"


def _names(db: Session, ids: set[str], viewer_id: str) -> dict[str, str]:
    ids = {i for i in ids if i and i != "agora"}
    if not ids:
        return {}
    try:
        from agora.modules.profile import api as prof

        out = dict(prof.visible_names(db, ids, viewer_id))
    except ImportError:
        out = {}
    if viewer_id in ids and viewer_id not in out and (me := db.get(User, viewer_id)):
        out[viewer_id] = me.display_name
    return out


def views(db: Session, versions: list[SSVersion], viewer_id: str) -> list[dict[str, Any]]:
    """Summaries for lists, in a fixed number of queries."""
    if not versions:
        return []
    ids = [v.id for v in versions]
    skills = {s.id: s for s in db.execute(select(SSSkill).where(SSSkill.id.in_({v.skill_id for v in versions}))).scalars()}
    sigs: dict[str, list[SSSignature]] = defaultdict(list)
    for s in db.execute(select(SSSignature).where(SSSignature.version_id.in_(ids)).order_by(SSSignature.created_at, SSSignature.id)).scalars():
        sigs[s.version_id].append(s)
    count: Counter[str] = Counter({k: n for k, n in db.execute(
        select(SSInstall.skill_id, func.count()).where(SSInstall.skill_id.in_(skills)).group_by(SSInstall.skill_id)).all()})
    gone = {r.version_id: r for r in db.execute(select(SSRevocation).where(SSRevocation.version_id.in_(ids))).scalars()}
    names = _names(db, {s.author_id for s in skills.values()} | {s.signer_id for v in sigs.values() for s in v}, viewer_id)
    return [_one(v, skills[v.skill_id], sigs[v.id], count[v.skill_id], gone.get(v.id), names, viewer_id) for v in versions]


def _one(v: SSVersion, skill: SSSkill, sigs: list[SSSignature], installs: int, gone: SSRevocation | None,
         names: dict[str, str], viewer_id: str) -> dict[str, Any]:
    r = v.test_results or {}
    return {
        "version_id": v.id, "skill_id": v.skill_id, "name": v.content.get("name") or skill.name, "version": v.version,
        "description": v.description, "changes": v.content.get("changes", ""), "status": v.status, "sha256": v.sha256,
        "author": {"id": skill.author_id, "name": names.get(skill.author_id, UNKNOWN)}, "mine": skill.author_id == viewer_id,
        "created_at": v.created_at, "published_at": v.published_at,
        "scan": v.scan, "tests": {"passed": r.get("passed"), "total": r.get("total") or len(v.content.get("tests", [])),
                                  "complete": r.get("complete", False), "runs": v.test_runs},
        "signers": [{"signer_id": s.signer_id, "kind": s.kind, "name": "Agora" if s.kind == "agora" else names.get(s.signer_id, UNKNOWN),
                     "public_key": s.public_key, "key_id": crypto.key_id(s.public_key), "signed_at": s.created_at} for s in sigs],
        "endorsements": sum(s.kind == "endorse" for s in sigs), "installs": installs,
        "withdrawn": {"why": CODES.get(gone.code, "Withdrawn."), "reason": gone.reason, "at": gone.created_at} if gone else None,
        "statement": service.STATEMENT,
    }


def full(db: Session, v: SSVersion, viewer_id: str) -> dict[str, Any]:
    """One version with everything needed to read it and to check it independently. The text of a withdrawn version is
    shown to its author only."""
    out = views(db, [v], viewer_id)[0]
    skill = service.skill_of(db, v)
    mine = skill.author_id == viewer_id
    readable = mine or v.status == "published"
    sigs = service.signatures(db, v.id)
    for row, s in zip(out["signers"], sigs, strict=True):
        row.update(signature=s.signature, statement=s.statement,
                   valid=service.agora_signature_ok(db, v, skill, sigs) if s.kind == "agora" else keys.signature_counts(db, s, skill, v))
    role = "author" if mine else "endorse"
    to_sign = service.statement_for(v, skill, role, viewer_id)
    history = db.execute(select(SSVersion).where(SSVersion.skill_id == v.skill_id).order_by(SSVersion.version.desc())).scalars()
    newest = service.latest_published(db, v.skill_id)
    return {**out, "content": v.content if readable else None, "test_results": v.test_results if readable else None,
            "recheck_results": v.recheck_results if readable else None,
            "sign_statement": to_sign, "sign_message_b64": crypto.b64(crypto.signature_message(to_sign)),
            "blockers": service.blockers(db, v, skill) if mine else [],
            "endorsed_by_me": any(s.kind == "endorse" and s.signer_id == viewer_id for s in sigs),
            "latest_version_id": newest.id if newest else None,
            "versions": [{"version_id": x.id, "version": x.version, "status": x.status, "published_at": x.published_at,
                          "changes": x.content.get("changes", "")} for x in history if mine or x.published_at is not None],
            "verification": service.verify_version(db, v)}


def search(db: Session, viewer_id: str, q: str | None = None, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    """The newest published version of each skill, by authors who are active and not blocked either way."""
    newest = (select(SSVersion.skill_id, func.max(SSVersion.version).label("n")).where(SSVersion.status == "published")
              .group_by(SSVersion.skill_id).subquery())
    stmt = (select(SSVersion).join(newest, (newest.c.skill_id == SSVersion.skill_id) & (newest.c.n == SSVersion.version))
            .join(SSSkill, SSSkill.id == SSVersion.skill_id).join(User, User.id == SSSkill.author_id)
            .where(User.status == "active").order_by(SSVersion.published_at.desc(), SSVersion.id))
    if blocked := service.blocked_ids(db, viewer_id):
        stmt = stmt.where(SSSkill.author_id.not_in(blocked))
    for word in (q or "").lower().split()[:8]:
        like = "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(or_(func.lower(SSVersion.description).like(like, escape="\\"), func.lower(SSSkill.name).like(like, escape="\\")))
    return views(db, list(db.execute(stmt.limit(limit).offset(offset)).scalars()), viewer_id)


def mine(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(SSVersion).join(SSSkill, SSSkill.id == SSVersion.skill_id).where(SSSkill.author_id == user_id)
                      .order_by(SSVersion.created_at.desc(), SSVersion.version.desc())).scalars()
    return views(db, list(rows), user_id)
