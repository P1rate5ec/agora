"""Collaboration agreements: plain-language, versioned, signed by every party (not legal advice).

draft -> proposed -> active (all signed) -> superseded by the next signed version; a proposed version goes back to draft
when a party asks for changes or someone leaves. Every change takes the agreement's row lock first, so two people
signing at once cannot both miss the other's signature.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import agreement_text as text
from .agreement_text import DISCLAIMER, SECTION_KEYS, TEMPLATE, template
from .models import LedgerAgreement, LedgerAgreementVersion, LedgerSignature

log = logging.getLogger("agora.ledger")
LIVE = ("active", "amended")
MAX_AGREEMENTS = 200  # per group
__all__ = ["DISCLAIMER", "SECTION_KEYS", "TEMPLATE", "template"]


def writable(db: Session, group_id: str, user_id: str) -> None:
    groups.require_member(db, group_id, user_id)
    if groups.get_group(db, group_id).status == "archived":
        raise Conflict("this group is archived; its ledger can only be read")


def get_agreement(db: Session, agreement_id: str, user_id: str, change: bool = False) -> LedgerAgreement:
    """The agreement, for a member of its group. An unknown id gets the same answer as someone else's agreement."""
    q = select(LedgerAgreement).where(LedgerAgreement.id == agreement_id).execution_options(populate_existing=True)
    if change and db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()
    db.flush()
    a = db.execute(q).scalar_one_or_none()
    if a is None:
        raise Forbidden("not a member of this group")
    groups.require_member(db, a.group_id, user_id)
    if change:
        writable(db, a.group_id, user_id)
    return a


def _versions(db: Session, agreement_id: str) -> list[LedgerAgreementVersion]:
    return list(db.execute(select(LedgerAgreementVersion).where(LedgerAgreementVersion.agreement_id == agreement_id)
                           .order_by(LedgerAgreementVersion.version)).scalars())


def _version(db: Session, agreement_id: str, version: int) -> LedgerAgreementVersion:
    v = db.execute(select(LedgerAgreementVersion).where(
        LedgerAgreementVersion.agreement_id == agreement_id, LedgerAgreementVersion.version == version)
        .execution_options(populate_existing=True)).scalar_one_or_none()
    if v is None:
        raise BadRequest("this agreement has no such version")
    return v


def signatures(db: Session, version_id: str) -> list[LedgerSignature]:
    return list(db.execute(select(LedgerSignature).where(LedgerSignature.version_id == version_id)
                           .order_by(LedgerSignature.signed_at)).scalars())


def _check_order(db: Session, group_id: str, order: list[str] | None, already: tuple[str, ...] = ()) -> list[str]:
    """People only (an AI agent cannot be an author); someone who left may keep the place they already had."""
    order = list(dict.fromkeys(order or []))
    allowed = {*groups.member_ids(db, group_id, humans_only=True), *already}
    if any(u not in allowed for u in order):
        raise BadRequest("the authorship order may only list people of this group")
    return order


def _parties(db: Session, group_id: str) -> list[str]:
    return groups.member_ids(db, group_id, humans_only=True)


def create_agreement(db: Session, group_id: str, user_id: str, title: str = "Collaboration agreement",
                     sections: dict[str, Any] | None = None, authorship_order: list[str] | None = None) -> LedgerAgreement:
    writable(db, group_id, user_id)
    if len(agreements_for_group(db, group_id)) >= MAX_AGREEMENTS:
        raise Conflict("this group has too many agreements")
    a = LedgerAgreement(group_id=group_id, title=title.strip()[:300] or "Collaboration agreement", created_by=user_id)
    db.add(a)
    db.flush()
    db.add(LedgerAgreementVersion(
        agreement_id=a.id, version=1, sections=text.clean_sections(sections), created_by=user_id,
        authorship_order=_check_order(db, group_id, authorship_order), parties=_parties(db, group_id)))
    db.flush()
    return a


def edit_draft(db: Session, agreement_id: str, user_id: str, sections: dict[str, Any] | None = None,
               authorship_order: list[str] | None = None, change_note: str | None = None,
               title: str | None = None, base_sha256: str | None = None) -> LedgerAgreementVersion:
    """`base_sha256`: the text the editor started from; refused when someone else saved in between."""
    a = get_agreement(db, agreement_id, user_id, change=True)
    v = _version(db, agreement_id, a.current_version)
    if a.status == "ended" or v.status != "draft":
        raise Conflict("only a draft can be edited; use amend to start a new version")
    if base_sha256 and base_sha256 != text.content_sha256(a, v):
        raise Conflict("someone else changed this draft; reload it to see their text")
    if title is not None:
        if a.active_version is not None:
            raise Conflict("the title is part of what was signed and stays")
        a.title = title.strip()[:300] or a.title
    if sections is not None:
        v.sections = text.clean_sections({**v.sections, **sections})
    if authorship_order is not None:
        v.authorship_order = _check_order(db, a.group_id, authorship_order, tuple(v.authorship_order))
    if change_note is not None:
        v.change_note = change_note[:1000]
    db.flush()
    return v


def amend(db: Session, agreement_id: str, user_id: str, change_note: str = "") -> LedgerAgreementVersion:
    """Start a new draft version, copied from the one in force. The signed one stays in force meanwhile."""
    a = get_agreement(db, agreement_id, user_id, change=True)
    if a.status == "ended":
        raise Conflict("agreement has ended")
    cur = _version(db, agreement_id, a.current_version)
    if cur.status in ("draft", "proposed"):
        raise Conflict("finish or withdraw the pending version first")
    base = _version(db, agreement_id, a.active_version) if a.active_version else cur
    nv = LedgerAgreementVersion(
        agreement_id=a.id, version=a.current_version + 1, sections=dict(base.sections), created_by=user_id,
        authorship_order=list(base.authorship_order), change_note=change_note[:1000], parties=_parties(db, a.group_id))
    db.add(nv)
    a.current_version = nv.version
    db.flush()
    return nv


def propose(db: Session, agreement_id: str, user_id: str) -> LedgerAgreementVersion:
    a = get_agreement(db, agreement_id, user_id, change=True)
    v = _version(db, agreement_id, a.current_version)
    if a.status == "ended" or v.status != "draft":
        raise Conflict("version is not a draft")
    v.parties = _parties(db, a.group_id)
    if len(v.parties) < 2:
        raise BadRequest("an agreement needs at least two human parties")
    v.status, v.returned = "proposed", None
    if a.active_version is None:
        a.status = "proposed"
    _tell(db, a, v.parties, user_id, "ledger.agreement_proposed", "Collaboration agreement to sign",
          "Read the new version and sign it, or ask for changes.")
    events.publish(db, "ledger.agreement_proposed", {"agreement_id": a.id, "group_id": a.group_id, "version": v.version})
    db.flush()
    return v


def _tell(db: Session, a: LedgerAgreement, people: list[str], skip: str | None, kind: str, title: str, body: str) -> None:
    for uid in dict.fromkeys(people):
        if uid != skip:
            notify(db, uid, kind, title, body, {"agreement_id": a.id, "group_id": a.group_id, "version": a.current_version})


def _back_to_draft(db: Session, a: LedgerAgreement, v: LedgerAgreementVersion, by: str | None, reason: str) -> list[str]:
    had = [s.user_id for s in signatures(db, v.id)]
    db.execute(delete(LedgerSignature).where(LedgerSignature.version_id == v.id))
    v.status = "draft"
    v.returned = {"by": by, "at": utcnow().isoformat(), "reason": reason[:1000]}
    if a.active_version is None:
        a.status = "draft"
    db.flush()
    return had


def withdraw(db: Session, agreement_id: str, user_id: str, reason: str = "") -> LedgerAgreementVersion:
    """A party asks for changes: the proposed version goes back to draft and the signatures on it are discarded."""
    a = get_agreement(db, agreement_id, user_id, change=True)
    v = _version(db, agreement_id, a.current_version)
    if a.status == "ended" or v.status != "proposed":
        raise Conflict("nothing to withdraw")
    if user_id not in v.parties:
        raise Forbidden("you are not a party to this version")
    _back_to_draft(db, a, v, user_id, reason)
    _tell(db, a, v.parties, user_id, "ledger.agreement_returned", "An agreement went back to draft",
          "Someone asked for changes, so signatures on this version no longer count.")
    return v


def _seal(db: Session, a: LedgerAgreement, v: LedgerAgreementVersion, sigs: list[LedgerSignature]) -> None:
    v.sealed_text = text.sealed_text(a, v, sigs)
    payload = v.sealed_text.encode()
    v.sha256 = hashlib.sha256(payload).hexdigest()
    try:
        from agora.modules.seal import api as seal_api

        with db.begin_nested():  # a failure here must not undo the signature that just completed the agreement
            res = seal_api.seal_payload(db, v.created_by, payload, "collaboration_agreement",
                                        {"agreement_id": a.id, "version": v.version, "group_id": a.group_id})
        v.seal_id = res.get("seal_id")
    except Exception:  # noqa: BLE001 - seal module off, missing or failing: keep the local hash
        log.info("seal unavailable for agreement %s, local sha256 only", a.id)


def sign(db: Session, agreement_id: str, user_id: str, version: int | None = None,
         content_sha256: str | None = None) -> dict[str, Any]:
    a = get_agreement(db, agreement_id, user_id, change=True)
    v = _version(db, agreement_id, version or a.current_version)
    if a.status == "ended" or v.status != "proposed":
        raise Conflict("this version is not open for signing")
    if user_id not in v.parties:
        raise Forbidden("you are not a party to this version")
    digest = text.content_sha256(a, v)
    if not content_sha256:
        raise BadRequest("open the agreement first: content_sha256 of the text you are signing is required")
    if content_sha256 != digest:
        raise Conflict("the text changed since you opened it; read it again before you sign")
    if any(s.user_id == user_id for s in signatures(db, v.id)):
        raise Conflict("already signed")
    db.add(LedgerSignature(version_id=v.id, user_id=user_id, content_sha256=digest))
    db.flush()
    sigs = signatures(db, v.id)
    activated = {s.user_id for s in sigs} >= set(v.parties)
    if activated:
        if a.active_version is not None:
            _version(db, agreement_id, a.active_version).status = "superseded"
        v.status = "active"
        a.active_version = v.version
        a.status = "active" if v.version == 1 else "amended"
        _seal(db, a, v, sigs)
        _tell(db, a, v.parties, user_id, "ledger.agreement_active", "Everyone signed your collaboration agreement",
              "This version is now in force.")
        events.publish(db, "ledger.agreement_active", {"agreement_id": a.id, "group_id": a.group_id, "version": v.version})
    db.flush()
    return {"signed": len(sigs), "needed": len(v.parties), "activated": activated}


def end(db: Session, agreement_id: str, user_id: str, reason: str = "") -> LedgerAgreement:
    """Any party may end a signed agreement; an unsigned one is discarded by its author or a party of the proposal."""
    a = get_agreement(db, agreement_id, user_id, change=True)
    if a.status == "ended":
        raise Conflict("agreement has already ended")
    active = _version(db, a.id, a.active_version) if a.active_version else None
    cur = _version(db, a.id, a.current_version)
    if user_id not in (active.parties if active else [a.created_by, *(cur.parties if cur.status == "proposed" else [])]):
        raise Forbidden("only someone who takes part in this agreement can end it")
    if cur.status in ("draft", "proposed") and cur is not active:
        cur.status = "withdrawn"
    a.status, a.ended_by, a.ended_at, a.end_reason = "ended", user_id, utcnow(), reason[:1000]
    if active or a.current_version > 1 or cur.returned or signatures(db, cur.id):
        _tell(db, a, [*(active.parties if active else []), *cur.parties], user_id, "ledger.agreement_ended",
              "A collaboration agreement was ended", "Its text and signatures stay readable.")
    events.publish(db, "ledger.agreement_ended", {"agreement_id": a.id, "group_id": a.group_id, "by": user_id})
    db.flush()
    return a


def person_left(db: Session, user_id: str, group_id: str | None = None) -> None:
    """Someone left the group (or Agora): a version waiting for their signature could never be completed, so it goes
    back to draft and the others are told. Signed versions stay as they are."""
    q = select(LedgerAgreement).join(LedgerAgreementVersion, (LedgerAgreementVersion.agreement_id == LedgerAgreement.id) & (
        LedgerAgreementVersion.version == LedgerAgreement.current_version)).where(LedgerAgreementVersion.status == "proposed",
                                                                                 LedgerAgreement.status != "ended")
    if group_id:
        q = q.where(LedgerAgreement.group_id == group_id)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update(of=LedgerAgreement)
    for a in db.execute(q).scalars().all():
        v = _version(db, a.id, a.current_version)
        if v.status == "proposed" and user_id in v.parties:
            _back_to_draft(db, a, v, None, "Someone who had to sign left the group.")
            _tell(db, a, [p for p in v.parties if p != user_id], None, "ledger.agreement_returned",
                  "An agreement went back to draft", "Someone who had to sign left the group. Check the text and propose it again.")


def agreement_dict(db: Session, a: LedgerAgreement, include_versions: bool = True, viewer_id: str | None = None) -> dict[str, Any]:
    """`viewer_id`: adds what this person can do, and hides versions a former member never signed."""
    out: dict[str, Any] = {"id": a.id, "group_id": a.group_id, "title": a.title, "status": a.status,
                           "current_version": a.current_version, "active_version": a.active_version,
                           "disclaimer": DISCLAIMER, "created_by": a.created_by, "end_reason": a.end_reason,
                           "ended_by": a.ended_by, "ended_at": a.ended_at.isoformat() if a.ended_at else None}
    if not include_versions:
        return out
    member = viewer_id is None or groups.is_member(db, a.group_id, viewer_id)
    if not member:  # how it ended is the group's own business once someone has left
        out.update(end_reason="", ended_by=a.ended_by if a.ended_by == viewer_id else None)
    out["versions"] = []
    ids: set[str] = {a.created_by, *([out["ended_by"]] if out["ended_by"] else [])}
    versions = _versions(db, a.id) if member else readable(db, a.id, viewer_id or "")[1]
    signed_here: list[str] = []
    for v in versions:
        sigs = signatures(db, v.id)
        signed = [s.user_id for s in sigs]
        if v.version == a.current_version:
            signed_here = signed
        ids |= {*v.parties, *v.authorship_order, *signed}
        out["versions"].append({
            "version": v.version, "status": v.status, "sections": v.sections, "authorship_order": v.authorship_order,
            "parties": v.parties, "signed_by": signed, "change_note": v.change_note, "seal_id": v.seal_id, "sha256": v.sha256,
            "signatures": [{"user_id": s.user_id, "signed_at": s.signed_at.isoformat()} for s in sigs],
            "content_sha256": text.content_sha256(a, v), "created_by": v.created_by, "created_at": v.created_at.isoformat(),
            "returned": v.returned})
    from .people import names

    out["people"] = names(db, ids)
    if viewer_id is not None:
        cur = next((v for v in versions if v.version == a.current_version), None)
        active = next((v for v in versions if v.version == a.active_version), None)
        now = _parties(db, a.group_id)
        out["former_member"] = not member
        out["my_turn"] = bool(member and a.status != "ended" and cur and cur.status == "proposed"
                              and viewer_id in cur.parties and viewer_id not in signed_here)
        can_end = viewer_id in active.parties if active else (
            viewer_id == a.created_by or bool(cur and cur.status == "proposed" and viewer_id in cur.parties))
        out["can_end"] = member and a.status != "ended" and can_end
        ref = active or (cur if cur and cur.status == "proposed" else None)
        out["membership_changes"] = {"joined": [u for u in now if ref and u not in ref.parties],
                                     "left": [u for u in ref.parties if u not in now] if ref else []} if member else None
        if member:
            out["people"].update(names(db, set(now)))
    return out


def agreements_for_group(db: Session, group_id: str) -> list[LedgerAgreement]:
    return list(db.execute(select(LedgerAgreement).where(LedgerAgreement.group_id == group_id)
                           .order_by(LedgerAgreement.created_at)).scalars())


def signed_by(db: Session, user_id: str) -> list[LedgerAgreement]:
    """Agreements this person signed, also in groups they have left."""
    ids = select(LedgerAgreementVersion.agreement_id).join(LedgerSignature, LedgerSignature.version_id == LedgerAgreementVersion.id
                                                           ).where(LedgerSignature.user_id == user_id)
    return list(db.execute(select(LedgerAgreement).where(LedgerAgreement.id.in_(ids))
                           .order_by(LedgerAgreement.created_at.desc())).scalars())


def readable(db: Session, agreement_id: str, user_id: str) -> tuple[LedgerAgreement, list[LedgerAgreementVersion]]:
    """The agreement and the versions this person may read: a member all, a former member those they signed."""
    a = db.get(LedgerAgreement, agreement_id)
    if a is None:
        raise Forbidden("not a member of this group")
    versions = _versions(db, a.id)
    if groups.is_member(db, a.group_id, user_id):
        return a, versions
    mine = [v for v in versions if any(s.user_id == user_id for s in signatures(db, v.id))]
    if not mine:
        raise Forbidden("not a member of this group")
    return a, mine


def authorship_order(db: Session, group_id: str) -> list[str]:
    """Authorship order of the newest active agreement of the group, or []."""
    for a in reversed(agreements_for_group(db, group_id)):
        if a.status in LIVE and a.active_version:
            return list(_version(db, a.id, a.active_version).authorship_order)
    return []
