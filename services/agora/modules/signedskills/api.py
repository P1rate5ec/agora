"""Functions other modules may call."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from agora.core.models import User

from . import agora_key, installs, revocations, service
from .models import SSInstall, SSKey, SSRevocation, SSSignature, SSSkill, SSVersion


def installed_skills(db: Session, target_kind: str, target_id: str) -> list[dict[str, Any]]:
    """The skills in force for a group ("group", group id) or an assistant ("agent", the agent's own USER id): version_id,
    name, version, instructions, allowed_tools, granted_scopes and sha256. Only versions that pass every check now.
    `instructions` is untrusted configuration: put it in messages, never a system prompt. `allowed_tools` and
    `granted_scopes` are always empty: a skill cannot widen an agent's permissions."""
    return installs.installed_for(db, target_kind, target_id)


def verify_version(db: Session, version_id: str) -> dict[str, Any]:
    v = db.get(SSVersion, version_id)
    return service.verify_version(db, v) if v else {"ok": False}


def _rows(db: Session, model, col, uid: str) -> list[dict]:
    return [{c.name: getattr(r, c.name) for c in model.__table__.columns}
            for r in db.execute(select(model).where(col == uid)).scalars()]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    skills = db.execute(select(SSSkill).where(SSSkill.author_id == user_id)).scalars().all()
    versions = [v for s in skills for v in db.execute(select(SSVersion).where(SSVersion.skill_id == s.id)
                                                      .order_by(SSVersion.version)).scalars()]
    return {"key": _rows(db, SSKey, SSKey.user_id, user_id), "skills": [{"id": s.id, "name": s.name} for s in skills],
            "versions": [{"id": v.id, "sha256": v.sha256, "status": v.status, "published_at": v.published_at,
                          "content": v.content, "test_results": v.test_results} for v in versions],
            "signatures": _rows(db, SSSignature, SSSignature.signer_id, user_id),
            "installs": _rows(db, SSInstall, SSInstall.installed_by, user_id),
            "withdrawals": _rows(db, SSRevocation, SSRevocation.revoked_by, user_id)}


def delete_user_data(db: Session, user_id: str) -> None:
    """Everything the member wrote or signed goes, text included. What stays names nobody: the withdrawal of each version
    that was public (id, hash, date), so installed copies stop and stay stopped; and skills they put into a group,
    which belong to the group."""
    for s in db.execute(select(SSSkill).where(SSSkill.author_id == user_id)).scalars().all():
        for v in db.execute(select(SSVersion).where(SSVersion.skill_id == s.id)).scalars().all():
            if v.published_at is not None:
                revocations.withdraw(db, v, "author_left", "")
                db.execute(update(SSRevocation).where(SSRevocation.version_id == v.id).values(revoked_by="", reason=""))
            db.execute(delete(SSSignature).where(SSSignature.version_id == v.id))
            db.execute(delete(SSInstall).where(SSInstall.version_id == v.id))
            db.delete(v)
        db.flush()
        db.execute(delete(SSInstall).where(SSInstall.skill_id == s.id))
        db.delete(s)
        db.flush()
    db.execute(delete(SSKey).where(SSKey.user_id == user_id))
    db.execute(delete(SSSignature).where(SSSignature.signer_id == user_id))
    agents = select(User.id).where(User.owner_user_id == user_id)
    db.execute(delete(SSInstall).where(SSInstall.target_kind == "agent",
                                       (SSInstall.target_id == user_id) | SSInstall.target_id.in_(agents)))
    db.execute(update(SSInstall).where(SSInstall.installed_by == user_id).values(installed_by=""))
    db.execute(update(SSRevocation).where(SSRevocation.revoked_by == user_id).values(revoked_by="", reason=""))
    db.flush()


PERIODIC_JOBS = [("signedskills.check_signing_key", agora_key.check_health, 3600)]
