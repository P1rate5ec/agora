"""Skills and their versions: draft, sign, test, publish, endorse, verify."""
from __future__ import annotations

import contextlib
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import agora_key, crypto, keys, packages, runner, scanner
from .models import SSRevocation, SSSignature, SSSkill, SSVersion

STATEMENT = ("A signature shows who vouches for this exact text and that it passed the listed tests in a locked room. "
             "It is not a guarantee of safety. Skill text is untrusted configuration and never widens an agent's permissions.")


# ---- who may write and endorse ----------------------------------------------------------------------------------------
def expert_evidence(db: Session, user_id: str) -> dict[str, Any]:
    """Field evidence for 'verified expert': works confirmed through the member's own ORCID record, or a career badge a
    moderator confirmed. Claimed works and signing in with ORCID alone are not evidence. Degrades to none."""
    papers, badges = 0, []
    with contextlib.suppress(Exception):
        from agora.modules.integrations import api as integ

        papers = sum(w.get("unverified") is False for w in integ.works_for(db, user_id))
    with contextlib.suppress(Exception):
        from agora.modules.profile import api as prof

        badges = [b for b in (prof.persona_for(db, user_id) or {}).get("badges") or [] if not str(b).upper().startswith("ORCID")]
    return {"papers": papers, "badges": badges, "verified": papers > 0 or bool(badges)}


def require_expert(db: Session, user_id: str) -> dict[str, Any]:
    ev = expert_evidence(db, user_id)
    if not ev["verified"]:
        raise Forbidden("Writing and endorsing skills needs proof of work in a field: connect ORCID and import your "
                        "publications, or have your career confirmed.")
    return ev


# ---- drafts -----------------------------------------------------------------------------------------------------------
def _checked(pkg: dict[str, Any]) -> dict[str, Any]:
    content = packages.validate(pkg)
    from agora.modules.moderation import api as mod

    for text in (content["name"], content["description"], content["changes"], content["instructions"]):
        allowed, reasons = mod.check_text(text) if text else (True, [])
        if not allowed:
            from agora.modules.moderation.api import plain_reasons

            raise BadRequest("text not allowed: " + plain_reasons(reasons))
    return content


def _fill(v: SSVersion, skill: SSSkill, content: dict[str, Any]) -> None:
    content = {**content, "version": v.version, "skill_id": skill.id}
    v.content, v.description, v.sha256, v.scan = content, content["description"], crypto.sha256_hex(content), scanner.scan(content)
    v.test_results, v.tests_passed, v.test_runs = None, False, 0


def create_version(db: Session, author_id: str, pkg: dict[str, Any], skill_id: str | None = None) -> SSVersion:
    require_expert(db, author_id)
    content = _checked(pkg)
    if skill_id:
        skill = db.execute(select(SSSkill).where(SSSkill.id == skill_id).with_for_update()).scalar_one_or_none()
        if skill is None or skill.author_id != author_id:
            raise NotFound("skill not found")
    else:
        skill = SSSkill(author_id=author_id, name=content["name"])
        db.add(skill)
        db.flush()
    n = db.execute(select(func.max(SSVersion.version)).where(SSVersion.skill_id == skill.id)).scalar() or 0
    v = SSVersion(skill_id=skill.id, version=n + 1)
    _fill(v, skill, content)
    try:
        with db.begin_nested():
            db.add(v)
    except IntegrityError as exc:
        raise Conflict("Another new version was saved at the same moment. Reload and try again.") from exc
    return v


def update_draft(db: Session, author_id: str, version_id: str, pkg: dict[str, Any]) -> SSVersion:
    """Replace the text of a version nobody has seen yet; its signature and test results go, they were for the old text."""
    v, skill = own_version(db, author_id, version_id, lock=True)
    if v.published_at is not None or v.status != "draft":
        raise Conflict("This version is public and cannot be changed. Make a new version.")
    require_expert(db, author_id)
    _fill(v, skill, _checked(pkg))
    db.execute(delete(SSSignature).where(SSSignature.version_id == v.id))
    if v.version == 1:
        skill.name = v.content["name"]
    db.flush()
    return v


def delete_draft(db: Session, author_id: str, version_id: str) -> None:
    v, skill = own_version(db, author_id, version_id, lock=True)
    if v.published_at is not None:
        raise Conflict("This version was public. Withdraw it instead.")
    db.execute(delete(SSSignature).where(SSSignature.version_id == v.id))
    db.delete(v)
    db.flush()
    if db.execute(select(SSVersion.id).where(SSVersion.skill_id == skill.id)).first() is None:
        db.delete(skill)
        db.flush()


def get_version(db: Session, version_id: str, lock: bool = False) -> SSVersion:
    stmt = select(SSVersion).where(SSVersion.id == version_id)
    v = db.execute(stmt.with_for_update() if lock else stmt).scalar_one_or_none()
    if v is None:
        raise NotFound("version not found")
    return v


def skill_of(db: Session, v: SSVersion) -> SSSkill:
    skill = db.get(SSSkill, v.skill_id)
    if skill is None:
        raise NotFound("version not found")
    return skill


def own_version(db: Session, user_id: str, version_id: str, lock: bool = False) -> tuple[SSVersion, SSSkill]:
    v = visible_version(db, user_id, version_id, lock)
    skill = skill_of(db, v)
    if skill.author_id != user_id:
        raise Forbidden("only the author can do this")
    return v, skill


def visible_version(db: Session, user_id: str, version_id: str, lock: bool = False) -> SSVersion:
    """A version `user_id` may know about: their own, or one that was published at some time (and no block either way).
    Anything else answers exactly like an id that does not exist."""
    v = get_version(db, version_id, lock)
    author = skill_of(db, v).author_id
    if author != user_id and (v.published_at is None or author in blocked_ids(db, user_id)):
        raise NotFound("version not found")
    return v


def blocked_ids(db: Session, user_id: str) -> set[str]:
    from agora.modules.moderation import api as mod

    return set(mod.blocked_ids(db, user_id))


# ---- signatures ------------------------------------------------------------------------------------------------------
def signatures(db: Session, version_id: str) -> list[SSSignature]:
    return list(db.execute(select(SSSignature).where(SSSignature.version_id == version_id)
                           .order_by(SSSignature.created_at, SSSignature.id)).scalars())


def statement_for(v: SSVersion, skill: SSSkill, role: str, signer_id: str) -> dict[str, Any]:
    return crypto.statement(role, skill_id=skill.id, name=v.content.get("name", ""), version=v.version,
                            author_id=skill.author_id, signer_id=signer_id, sha256=v.sha256)


def _add_signature(db: Session, v: SSVersion, skill: SSSkill, user_id: str, kind: str, sig: str) -> SSSignature:
    if v.status == "revoked":
        raise Conflict("This version was withdrawn.")
    key = keys.current(db, user_id)
    if key is None:
        raise BadRequest("Set up your signing key first.")
    st = statement_for(v, skill, kind, user_id)
    if not crypto.verify_bytes(key.public_key, sig, crypto.signature_message(st)):
        raise BadRequest("The signature does not match your current key and this exact version.")
    db.execute(delete(SSSignature).where(  # an earlier one made with a key that no longer counts gives way
        SSSignature.version_id == v.id, SSSignature.signer_id == user_id, SSSignature.kind == kind,
        SSSignature.key_id != key.id))
    row = SSSignature(version_id=v.id, signer_id=user_id, kind=kind, signature=sig, public_key=key.public_key, key_id=key.id,
                      statement=st)
    try:
        with db.begin_nested():
            db.add(row)
    except IntegrityError as exc:
        raise Conflict("You have already signed this version.") from exc
    return row


def author_sign(db: Session, user_id: str, version_id: str, sig: str) -> SSVersion:
    v, skill = own_version(db, user_id, version_id, lock=True)
    if v.published_at is not None:
        raise Conflict("This version is already signed and public.")
    require_expert(db, user_id)
    _add_signature(db, v, skill, user_id, "author", sig)
    publish_if_ready(db, v, skill)
    return v


def endorse(db: Session, user_id: str, version_id: str, sig: str) -> SSVersion:
    v = visible_version(db, user_id, version_id, lock=True)
    skill = skill_of(db, v)
    if skill.author_id == user_id:
        raise Forbidden("Authors cannot endorse their own skill.")
    if v.status != "published":
        raise Conflict("Only a published version can be endorsed.")
    require_expert(db, user_id)
    _add_signature(db, v, skill, user_id, "endorse", sig)
    notify(db, skill.author_id, "signedskills.endorsed", f"Your skill {v.content['name']} was endorsed",
           "A verified expert signed it.", {"link": f"/signed-skills/{v.id}"})
    return v


def withdraw_endorsement(db: Session, user_id: str, version_id: str) -> SSVersion:
    v = get_version(db, version_id)
    row = db.execute(select(SSSignature).where(SSSignature.version_id == v.id, SSSignature.signer_id == user_id,
                                               SSSignature.kind == "endorse")).scalar_one_or_none()
    if row is None:
        raise NotFound("version not found")  # the same as for an unknown one: a draft stays unseen
    db.delete(row)
    db.flush()
    return v


# ---- tests and publishing --------------------------------------------------------------------------------------------
def run_tests(db: Session, user_id: str, version_id: str, consent: bool = False) -> SSVersion:
    """Run the tests, or go on with a run that has not finished. On a published version the result is a re-check: the
    results it was published with stay as they are."""
    v, skill = own_version(db, user_id, version_id)
    if v.status == "revoked":
        raise Conflict("This version was withdrawn.")
    public = v.published_at is not None
    before = v.recheck_results if public else v.test_results
    done = before["cases"] if before and not before.get("complete", True) else None
    sha = v.sha256
    res = runner.run_tests(db, user_id, v.content, done, confidential=not public and not consent)
    v = get_version(db, version_id, lock=True)  # the model calls took a while: write only if the text is still the same
    db.refresh(v)
    if v.sha256 != sha or v.status == "revoked":
        raise Conflict("The skill changed while its tests ran. Run them again.")
    res = {**res, "finished_at": utcnow().isoformat() if res["complete"] else None}
    if public:
        v.recheck_results = res
        if res["all_passed"] and not agora_signature_ok(db, v, skill):
            _countersign(db, v, skill, res)  # Agora's key changed and the old one is no longer trusted
    else:
        v.test_results, v.tests_passed = res, res["all_passed"]
        v.test_runs += res["complete"]
        publish_if_ready(db, v, skill)
    db.flush()
    return v


def publish(db: Session, user_id: str, version_id: str) -> SSVersion:
    """Ask again for Agora's countersignature, for a version that has everything else."""
    v, skill = own_version(db, user_id, version_id, lock=True)
    if v.published_at is None:
        left = blockers(db, v, skill)
        if left and not agora_key.ready():
            raise agora_key.SigningKeyMissing()
        if left:
            raise Conflict(left[0]["text"])
        publish_if_ready(db, v, skill)
    return v


def blockers(db: Session, v: SSVersion, skill: SSSkill) -> list[dict[str, str]]:
    """What still stands between a draft and publication, in plain words."""
    if v.status != "draft":
        return []
    out = []
    if not v.scan.get("clean"):
        out.append({"code": "scan", "text": "The automatic check found wording that has to change first."})
    if not v.tests_passed:
        out.append({"code": "tests", "text": "Its tests have not all passed yet."})
    if not any(s.kind == "author" and keys.signature_counts(db, s, skill, v) for s in signatures(db, v.id)):
        out.append({"code": "sign", "text": "It still needs your signature."})
    if not agora_key.ready():
        out.append({"code": "signing_key_missing", "text": agora_key.MISSING})
    return out


def publish_if_ready(db: Session, v: SSVersion, skill: SSSkill) -> bool:
    """Agora countersigns once: author signed, tests all passed, scan clean."""
    if v.status != "draft" or blockers(db, v, skill):
        return False
    _countersign(db, v, skill, v.test_results or {})
    v.status, v.published_at = "published", utcnow()
    skill.name = v.content["name"]
    db.flush()
    events.publish(db, "signedskills.published", {"version_id": v.id, "skill_id": v.skill_id})
    from . import installs

    installs.tell_about_update(db, v)
    return True


def _countersign(db: Session, v: SSVersion, skill: SSSkill, results: dict[str, Any]) -> None:
    author = next(s for s in signatures(db, v.id) if s.kind == "author")
    pub = agora_key.current_public_key()
    st = {**statement_for(v, skill, "agora", "agora"), "author_key": author.public_key, "author_signature": author.signature,
          "tests_passed": results.get("passed", 0), "tests_total": results.get("total", 0), "text_check": "clean",
          "key_id": crypto.key_id(pub) if pub else "", "signed_at": utcnow().replace(microsecond=0).isoformat()}
    sig, pub_used, kid = agora_key.sign(crypto.signature_message(st))
    db.execute(delete(SSSignature).where(SSSignature.version_id == v.id, SSSignature.kind == "agora"))
    db.add(SSSignature(version_id=v.id, signer_id="agora", kind="agora", signature=sig, public_key=pub_used, key_id=kid,
                       statement=st))
    db.flush()


# ---- verification ----------------------------------------------------------------------------------------------------
def agora_signature_ok(db: Session, v: SSVersion, skill: SSSkill, sigs: list[SSSignature] | None = None) -> bool:
    """Agora's countersignature: by a key we trust today, over this version, this author signature and passed tests."""
    sigs = signatures(db, v.id) if sigs is None else sigs
    row = next((s for s in sigs if s.kind == "agora"), None)
    author = next((s for s in sigs if s.kind == "author" and s.signer_id == skill.author_id), None)
    if row is None or author is None or not row.statement or agora_key.trusted_keys().get(row.key_id) != row.public_key:
        return False
    st = row.statement
    expected = {**statement_for(v, skill, "agora", "agora"), "author_key": author.public_key,
                "author_signature": author.signature, "key_id": row.key_id}
    return (all(st.get(k) == x for k, x in expected.items()) and st.get("tests_total", 0) > 0
            and st.get("tests_passed") == st.get("tests_total")
            and crypto.verify_bytes(row.public_key, row.signature, crypto.signature_message(st)))


def verify_version(db: Session, v: SSVersion) -> dict[str, Any]:
    """Check everything again now: hash, author and Agora signatures, tests, automatic check, withdrawal, author.
    `status`: ok | withdrawn | paused (the reason is not the skill's text and may pass) | broken; `why` in plain words."""
    skill, sigs = skill_of(db, v), signatures(db, v.id)
    hash_ok = crypto.sha256_hex(v.content) == v.sha256 and v.content.get("version") == v.version and v.content.get("skill_id") == skill.id
    author_ok = any(s.kind == "author" and s.signer_id == skill.author_id
                    and keys.signature_counts(db, s, skill, v) for s in sigs)
    agora_row = next((s for s in sigs if s.kind == "agora"), None)
    agora_ok = agora_signature_ok(db, v, skill, sigs)
    revoked = v.status == "revoked" or db.execute(select(SSRevocation.id).where(SSRevocation.version_id == v.id)).first() is not None
    author = db.get(User, skill.author_id)
    author_active = author is not None and author.status not in ("banned", "deleted")
    scan_ok = bool(v.scan.get("clean"))
    ok = (hash_ok and author_ok and agora_ok and not revoked and scan_ok and v.tests_passed and author_active
          and v.published_at is not None)
    if ok:
        status, why = "ok", ""
    elif revoked:
        status, why = "withdrawn", "This version was withdrawn."
    elif v.published_at is None:
        status, why = "draft", "This version is not published."
    elif not author_active:
        status, why = "paused", "Its author's account is suspended."
    elif agora_row is not None and agora_row.key_id not in agora_key.trusted_keys():
        status, why = "paused", "Agora cannot confirm its own signature right now. The skill is not at fault and comes back once Agora staff fix it."
    else:
        status, why = "broken", "The text or a signature no longer matches."
    return {"ok": ok, "status": status, "why": why, "hash_ok": hash_ok, "author_signature_ok": author_ok,
            "agora_countersignature_ok": agora_ok, "revoked": revoked, "scan_clean": scan_ok, "tests_passed": v.tests_passed,
            "author_active": author_active}


def author_of(db: Session, version_id: str) -> str:
    return skill_of(db, get_version(db, version_id)).author_id


def latest_published(db: Session, skill_id: str) -> SSVersion | None:
    return db.execute(select(SSVersion).where(SSVersion.skill_id == skill_id, SSVersion.status == "published")
                      .order_by(SSVersion.version.desc()).limit(1)).scalar_one_or_none()
