"""Sealing a record and checking an exported copy."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.ids import utcnow
from agora.core.release_gate import FeatureUnavailable

from . import access, canonical, service, verify
from .models import HHRecord

HOW = ("`canonical` is the sealed text; content_sha256 is its SHA-256. Each name, note and reference in `openings` "
       "has a salted SHA-256 inside that text. Agora signs 'agora-human-hand/v1|<content_sha256>' with Ed25519 "
       "(Agora's own signature, not an independent timestamp; `seal`, when present, adds one). Check the file on "
       "Agora's verify page, or offline with verify.py.")


def _body(db: Session, r: HHRecord, sealed_at: str) -> tuple[dict, dict]:
    openings: dict[str, Any] = {"work": None, "contributions": {}, "entries": {}, "people": {}}
    work = None
    if r.item_id:
        openings["work"], work = canonical.salted({"item_id": r.item_id})
    people: dict[str, int] = {}
    contributions = []
    for n, e in enumerate(service.entries(db, r.id), start=1):
        person = people.setdefault(e.user_id, len(people) + 1)
        opening, commitment = canonical.salted({"name": access.name_of(db, e.user_id), "summary": e.summary})
        refs, ref_marks = [], []
        for x in e.evidence:
            o, c = canonical.salted({"label": x.get("label") or "", "ref": x.get("ref") or "",
                                     "sha256": x.get("sha256")})
            refs.append(o)
            ref_marks.append({"type": x["type"], "commitment": c})
        openings["contributions"][str(n)] = {**opening, "evidence": refs}
        openings["entries"][e.id] = str(n)
        openings["people"][str(n)] = e.user_id
        contributions.append({"n": n, "person": person, "category": e.category,
                              "category_label": service.CATEGORIES[e.category], "happened_at": e.happened_at,
                              "confirmed_at": e.confirmed_at.isoformat() if e.confirmed_at else None,
                              "commitment": commitment, "evidence": ref_marks})
    prev = db.get(HHRecord, r.previous_id) if r.previous_id else None
    body = {"format": canonical.BODY_FORMAT, "record_id": r.id, "version": r.version or 1, "title": r.title,
            "previous": {"record_id": prev.id, "content_sha256": prev.record_sha256} if prev else None,
            "sealed_at": sealed_at, "statement": service.STATEMENT, "work": work, "contributions": contributions,
            "ai_involvement": [{k: v for k, v in service.ai_dict(a).items() if k != "id"}
                               for a in service.ai_uses(db, r.id)]}
    return body, openings


def seal(db: Session, r: HHRecord, user_id: str) -> HHRecord:
    service.draft(r)
    es = service.entries(db, r.id)
    if not es:
        raise ValueError("add at least one human contribution first")
    if any(e.confirmed_at is None for e in es):
        raise ValueError("every contributor must confirm their entries before sealing")
    now = utcnow()
    body, openings = _body(db, r, now.isoformat())
    text = canonical.dumps(body)
    r.canonical, r.openings, r.record_sha256 = text, openings, canonical.sha256(text)
    r.signature, r.public_key = canonical.sign(r.record_sha256), canonical.public_key_b64()
    r.seal_id = None
    if access.running("seal"):
        try:
            from agora.modules.seal import api as seal_api

            r.seal_id = seal_api.seal_hash(db, user_id, r.record_sha256, "human_hand_record",
                                           {"humanhand_record_id": r.id})["seal_id"]
        except (ImportError, FeatureUnavailable):
            pass
    r.status, r.sealed_at = "sealed", now
    db.flush()
    events.publish(db, "humanhand.sealed", {"record_id": r.id, "item_id": r.item_id, "seal_id": r.seal_id})
    service.tell(db, r, {e.user_id for e in es} | {r.created_by}, user_id, "sealed", "A record you are in was sealed")
    return r


def seal_proof(db: Session, seal_id: str | None) -> dict | None:
    if not seal_id or not access.running("seal"):
        return None
    try:
        from agora.modules.seal import api as seal_api

        return seal_api.proof_bundle(db, seal_id)
    except (ImportError, FeatureUnavailable):
        return None


def export(db: Session, r: HHRecord, viewer_id: str) -> dict:
    """The verifiable file. Links the viewer cannot open are left out of `openings` (the sealed text is the same
    for everybody)."""
    if r.status != "sealed":
        raise ValueError("seal the record first; only a sealed record can be verified")
    if not r.canonical or not r.signature:
        raise ValueError("this record was sealed without a verifiable copy; make an amended version and seal it")
    o = r.openings or {}
    body = json.loads(r.canonical)
    work = o.get("work")
    if work and access.item_state(db, work["item_id"], viewer_id)[0] != "ok" and viewer_id != r.created_by:
        work = None
    contributions = {}
    for c in body["contributions"]:
        n = str(c["n"])
        given = (o.get("contributions") or {}).get(n)
        if not given:
            continue
        refs = [x if x is None or access.can_see_evidence(db, m["type"], x["ref"], viewer_id) else None
                for x, m in zip(given.get("evidence") or [], c["evidence"], strict=False)]
        contributions[n] = {**given, "evidence": refs}
    return {"format": canonical.EXPORT_FORMAT, "canonical": r.canonical, "content_sha256": r.record_sha256,
            "signature": {"algorithm": "ed25519", "public_key": r.public_key, "signature": r.signature},
            "openings": {"work": work, "contributions": contributions}, "seal": seal_proof(db, r.seal_id),
            "how_to_verify": HOW, "statement": service.STATEMENT}


def lookup(db: Session, content_sha256: str, signature: str | None) -> dict:
    """What Agora knows about a fingerprint. Reveals nothing about the record beyond what its holder has."""
    content_sha256 = content_sha256.lower()
    r = db.execute(select(HHRecord).where(HHRecord.record_sha256 == content_sha256,
                                          HHRecord.status == "sealed")).scalars().first()
    keys = [canonical.public_key_b64()] + ([r.public_key] if r and r.public_key else [])
    signed = bool(signature) and any(canonical.signature_ok(content_sha256, signature or "", k) for k in keys)
    known = bool(r and r.canonical and canonical.sha256(r.canonical) == content_sha256)
    superseded = bool(r and db.execute(select(HHRecord.id).where(HHRecord.previous_id == r.id,
                                                                 HHRecord.status == "sealed")).first())
    return {"known": known, "signature_ok": signed, "superseded": superseded,
            "sealed_at": r.sealed_at.isoformat() if known and r and r.sealed_at else None}


def check(db: Session, record: dict) -> dict:
    """Verdict on an exported file: unchanged | changed | not_recognised."""
    result = verify.check(record)
    sig = record.get("signature")
    sig = sig.get("signature") if isinstance(sig, dict) else None
    sha = record.get("content_sha256")
    known = lookup(db, sha if isinstance(sha, str) else "", sig if isinstance(sig, str) else None)
    recognised = known["known"] or known["signature_ok"]
    verdict = "changed" if not result["ok"] else "unchanged" if recognised else "not_recognised"
    return {"verdict": verdict, "withheld": result["withheld"], "checks": result["checks"], **known,
            "statement": service.STATEMENT}
