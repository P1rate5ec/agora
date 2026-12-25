"""Withdrawing versions, and the list of withdrawn versions that Agora signs."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import Conflict, Forbidden
from agora.core.ids import utcnow

from . import agora_key, crypto, installs, service
from .models import SSKey, SSRevocation, SSSignature, SSSkill, SSVersion

# code -> what members are told
CODES = {
    "author": "Withdrawn by its author.",
    "staff": "Withdrawn by Agora staff.",
    "key_compromised": "Withdrawn because its author's signing key was stolen.",
    "author_left": "Withdrawn because its author left Agora.",
}


def revoke(db: Session, user_id: str, is_admin: bool, version_id: str, reason: str) -> SSVersion:
    v = service.visible_version(db, user_id, version_id, lock=True) if not is_admin else service.get_version(db, version_id, lock=True)
    author = service.skill_of(db, v).author_id
    if author != user_id and not is_admin:
        raise Forbidden("only the author or an admin can withdraw a skill")
    if v.published_at is None:
        raise Conflict("This version was never public. Delete the draft instead.")
    withdraw(db, v, "author" if author == user_id else "staff", user_id, reason)
    return v


def withdraw(db: Session, v: SSVersion, code: str, by: str, reason: str = "") -> None:
    if v.status == "revoked":
        return
    v.status = "revoked"
    db.add(SSRevocation(version_id=v.id, sha256=v.sha256, code=code, revoked_by=by, reason=reason.strip()[:1000]))
    db.flush()
    events.publish(db, "signedskills.revoked", {"version_id": v.id})
    installs.tell_about_withdrawal(db, v, CODES[code], reason.strip()[:300])


def withdraw_signed_with(db: Session, key: SSKey) -> int:
    """A stolen key: every public version it signed as author is withdrawn; its endorsements are removed."""
    n = 0
    for s in db.execute(select(SSSignature).where(SSSignature.key_id == key.id)).scalars().all():
        if s.kind == "endorse":
            db.delete(s)
            continue
        v = db.get(SSVersion, s.version_id)
        if v is not None and v.status == "published":
            withdraw(db, v, "key_compromised", key.user_id)
            n += 1
        elif v is not None and v.status == "draft":
            db.delete(s)
    db.flush()
    return n


def listing(db: Session) -> list[dict[str, Any]]:
    """Withdrawn versions that were public. Names are left out once the author deleted their account."""
    rows = db.execute(select(SSRevocation).order_by(SSRevocation.created_at.desc(), SSRevocation.id)).scalars().all()
    ids = [r.version_id for r in rows]
    names = {vid: (name, n) for vid, name, n in db.execute(
        select(SSVersion.id, SSSkill.name, SSVersion.version).join(SSSkill, SSSkill.id == SSVersion.skill_id)
        .where(SSVersion.id.in_(ids), SSVersion.published_at.is_not(None))).all()} if ids else {}
    return [{"version_id": r.version_id, "sha256": r.sha256, "code": r.code, "why": CODES.get(r.code, "Withdrawn."),
             "reason": r.reason, "revoked_at": r.created_at, "name": names.get(r.version_id, (None, None))[0],
             "version": names.get(r.version_id, (None, None))[1]} for r in rows]


def signed_list(db: Session) -> dict[str, Any]:
    """The same list as a document with Agora's signature over it (domain-separated, newest signing key)."""
    pub = agora_key.current_public_key()
    entries = [{"version_id": r["version_id"], "sha256": r["sha256"], "code": r["code"],
                "revoked_at": r["revoked_at"].replace(microsecond=0, tzinfo=None).isoformat() + "Z"} for r in listing(db)]
    entries.sort(key=lambda e: e["version_id"])
    doc = {"format": "agora-skill-revocations", "version": 2, "issued_at": utcnow().replace(microsecond=0, tzinfo=None).isoformat() + "Z",
           "count": len(entries), "entries": entries, "key_id": crypto.key_id(pub) if pub else ""}
    sig, pub_used, _ = agora_key.sign(crypto.REVOCATIONS_DOMAIN + crypto.canonical(doc))
    return {"list": doc, "signature": sig, "public_key": pub_used}
