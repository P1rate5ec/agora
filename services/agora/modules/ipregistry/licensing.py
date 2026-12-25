"""What a title is built on (declared sources) and the terms it travels with."""
from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict

from . import optional
from . import terms as T
from . import titles as TT
from .models import IPEdge, IPTerms, IPTitle

MAX_EDGES, MAX_WALK = 200, 2000


def _web_address(url: str) -> str:
    url = url.strip()[:1000]
    if url:
        try:
            parts = urlsplit(url)
        except ValueError:
            parts = None
        if parts is None or parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("the address must start with http:// or https://")
    return url


def _reaches(db: Session, start: str, target: str) -> bool:
    """Is `target` already (directly or not) among what `start` is built on?"""
    seen, todo = {start}, [start]
    while todo and len(seen) < MAX_WALK:
        rows = db.execute(select(IPEdge.parent_title_id).where(IPEdge.title_id.in_(todo), IPEdge.parent_title_id.is_not(None))).scalars()
        todo = [p for p in set(rows) if p and p not in seen]
        if target in todo:
            return True
        seen.update(todo)
    return False


def add_edge(db: Session, t: IPTitle, actor_id: str, parent_title_id: str | None = None, external: dict | None = None,
             licence: str | None = None, evidence: list | None = None, consent_ref: str | None = None,
             strict: bool = False) -> IPEdge:
    """`strict` (members' own input): no loops, no duplicates."""
    if bool(parent_title_id) == bool(external):
        raise ValueError("give exactly one of parent_title_id or external")
    if len(edges_of(db, t.id)) >= MAX_EDGES:
        raise Conflict(f"at most {MAX_EDGES} sources for one title")
    if parent_title_id:
        if parent_title_id == t.id or db.get(IPTitle, parent_title_id) is None:
            raise ValueError("parent title not found")
        if strict and any(e.parent_title_id == parent_title_id for e in edges_of(db, t.id)):
            raise Conflict("this source is already listed")
        if strict and _reaches(db, parent_title_id, t.id):
            raise ValueError("that item is itself built on this one; a source cannot run in a circle")
    else:
        external = {"name": str((external or {}).get("name") or "").strip()[:300],
                    "url": _web_address(str((external or {}).get("url") or "")),
                    "kind": str((external or {}).get("kind") or "dataset")[:32]}
        if not external["name"] and not external["url"]:
            raise ValueError("external source needs a name or url")
    lic = T.normalize_key(licence) if licence else None
    e = IPEdge(title_id=t.id, parent_title_id=parent_title_id, external=external, licence=lic,
               evidence=[str(x)[:500] for x in (evidence or [])][:50], consent_ref=(consent_ref or None), added_by=actor_id)
    db.add(e)
    db.flush()
    TT._event(db, t.id, "derived_from_added", actor_id, {"edge_id": e.id, "parent_title_id": parent_title_id})
    return e


def remove_edge(db: Session, t: IPTitle, edge_id: str, actor_id: str) -> None:
    """The line goes; that it was once declared stays in the title's history."""
    e = db.get(IPEdge, edge_id)
    if e is None or e.title_id != t.id:
        raise ValueError("source not found")
    TT._event(db, t.id, "derived_from_removed", actor_id, {"edge_id": e.id, "parent_title_id": e.parent_title_id,
                                                          "name": (e.external or {}).get("name")})
    db.delete(e)
    db.flush()


def edges_of(db: Session, title_id: str) -> list[IPEdge]:
    return list(db.execute(select(IPEdge).where(IPEdge.title_id == title_id).order_by(IPEdge.created_at)).scalars())


def edge_dict(e: IPEdge) -> dict[str, Any]:
    return {"id": e.id, "relation": "derived_from", "title_id": e.title_id, "parent_title_id": e.parent_title_id,
            "external": e.external, "licence": e.licence, "evidence": e.evidence or [], "consent_ref": e.consent_ref,
            "added_by": e.added_by, "created_at": e.created_at.isoformat()}


def attach_terms(db: Session, t: IPTitle, actor_id: str, licence_key: str, field_of_use: str | None = None,
                 expires_on: str | None = None, custom_text: str | None = None, declared: dict | None = None) -> IPTerms:
    props = T.properties_for(licence_key, field_of_use, expires_on, declared)
    if props["licence_key"] == "custom" and not (custom_text or "").strip():
        raise ValueError("custom licence needs custom_text")
    t = TT.lock(db, t)
    if TT.visibility_of(t) == "public":
        optional.check_public_text(custom_text, field_of_use)
    prev = db.execute(select(IPTerms).where(IPTerms.title_id == t.id).order_by(IPTerms.version.desc())).scalars().first()
    for old in db.execute(select(IPTerms).where(IPTerms.title_id == t.id, IPTerms.active.is_(True))).scalars():
        old.active = False
    # the terms are bound to the item's fingerprint: hash(item sha256 + canonical terms)
    canon = json.dumps({"item_sha256": t.sha256, "properties": props, "custom_text": custom_text or ""}, sort_keys=True)
    th = hashlib.sha256(canon.encode()).hexdigest()
    row = IPTerms(title_id=t.id, version=(prev.version + 1) if prev else 1, licence_key=props["licence_key"],
                  properties=props, custom_text=custom_text or None, terms_sha256=th, attached_by=actor_id, active=True)
    db.add(row)
    db.flush()
    row.seal_id = optional.seal_hash(db, actor_id, th, "ip_terms", {"ipregistry_terms_id": row.id})
    TT._event(db, t.id, "terms_attached", actor_id, {"terms_id": row.id, "version": row.version, "licence_key": row.licence_key})
    if prev is not None:
        TT.tell_parties(db, t, "ipregistry.terms_changed", "The terms of a title changed",
                        "The new terms count from now on; what people received under the old ones stays under those.", skip=actor_id)
    db.flush()
    return row


def active_terms(db: Session, title_id: str) -> IPTerms | None:
    return db.execute(select(IPTerms).where(IPTerms.title_id == title_id, IPTerms.active.is_(True))
                      .order_by(IPTerms.version.desc())).scalars().first()


def terms_dict(r: IPTerms | None) -> dict | None:
    if r is None:
        return None
    entry = T.LICENCE_CATALOGUE[r.licence_key]
    return {"id": r.id, "title_id": r.title_id, "version": r.version, "licence_key": r.licence_key,
            "licence_name": entry["name"], "summary": entry["summary"], "official_url": entry["official_url"],
            "text": T.text_of(r.licence_key, r.properties, r.custom_text),
            "properties": r.properties, "custom_text": r.custom_text, "terms_sha256": r.terms_sha256,
            "seal_id": r.seal_id, "active": r.active, "attached_by": r.attached_by, "created_at": r.created_at.isoformat()}


def terms_history(db: Session, title_id: str) -> list[dict | None]:
    rows = db.execute(select(IPTerms).where(IPTerms.title_id == title_id).order_by(IPTerms.version.desc())).scalars()
    return [terms_dict(r) for r in rows]
