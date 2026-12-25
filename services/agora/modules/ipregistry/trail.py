"""Trail layer: one time-ordered timeline of what existed when and who did what, for a Title or a legacy record.

Sources: seals (seal.api), the contribution ledger (ledger.api.contributions_for), vault entry timestamps via
vault.api.entry_seal_id + seal.api (never content), and registry events. Every source is optional.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import optional, people, versions, views
from . import titles as TT
from .models import IPEvent, IPRecord, IPTerms, IPTitle
from .service import CREATOR_VIEW, STATEMENT, is_party, ledger_visible_to

TRAIL_STATEMENT = ("This timeline shows when fingerprints, ledger entries and registry events were recorded. A "
                   "timestamp proves a file existed unchanged no later than that moment; it does not prove who made "
                   "it, who owns it, or that it is original, and gives no patent priority. " + STATEMENT)


def _iso(v: Any) -> str:
    return v.isoformat() if hasattr(v, "isoformat") else str(v or "")


def _seal_entry(db: Session, seal_id: str | None, source: str, ref: dict) -> dict | None:
    s = optional.get_seal(db, seal_id)
    if not s:
        return None
    return {"at": _iso(s["created_at"]), "source": source, "kind": "sealed", "actor_id": s["owner_id"],
            "sha256": s["sha256"], "seal_id": seal_id, "ref": ref}


def _ledger(db: Session, meta: dict, owner_id: str | None, viewer_id: str | None = CREATOR_VIEW) -> list[dict]:
    sid = (meta or {}).get("ledger_subject_id")
    if not sid:
        return []
    entries = optional.ledger_entries(db, meta.get("ledger_subject_kind", "project"), sid)
    # `at` is when Agora wrote the entry down. The day its author gives is their own statement and never moves the line.
    return [{"at": str(e.get("logged_at") or e.get("date") or ""), "source": "ledger", "kind": f"contribution:{e.get('kind')}",
             "actor_id": e.get("user_id"), "status": e.get("status"), "hashes": e.get("hashes") or [],
             "ref": {"ledger_contribution_id": e.get("id"), "stated_date": e.get("date")}} for e in ledger_visible_to(db, entries, owner_id, viewer_id)]


def _vault(db: Session, meta: dict, owner_id: str | None) -> list[dict]:
    """Only the item creator's own vault entries (also checked at creation; this covers rows stored before that)."""
    out = []
    for entry_id in (meta or {}).get("vault_entry_ids", [])[:200]:
        try:
            from agora.modules.vault import api as vault_api

            mine = owner_id is not None and vault_api.entry_owner_id(db, entry_id) == owner_id
            seal_id = vault_api.entry_seal_id(db, entry_id) if mine else None
        except optional.OFF:
            return out
        e = _seal_entry(db, seal_id, "vault", {"vault_entry_id": entry_id})
        if e:
            out.append(e)
    return out


def _versions(db: Session, item: IPRecord | IPTitle, key: str) -> list[dict | None]:
    have = versions.rows(db, item.id)
    if not have:
        return [_seal_entry(db, item.seal_id, "seal", {key: item.id})]
    return [_seal_entry(db, v.seal_id, "seal", {key: item.id, **({"version": v.version} if len(have) > 1 else {})}) for v in have]


def trail_for(db: Session, item_id: str, viewer_id: str | None = CREATOR_VIEW) -> list[dict]:
    """Time-ordered events for a Title id or a legacy IP record id ([] if unknown). Metadata only.
    Ledger lines appear only for a viewer who is in the ledger's group (default: the item creator's own view). Someone
    who only sees the public page gets the public events and times, without seal ids or vault timestamps."""
    items: list[dict | None] = []
    t = db.get(IPTitle, item_id)
    if t is not None:
        inside = viewer_id == CREATOR_VIEW or TT.is_insider(db, t, viewer_id)
        items += _versions(db, t, "title_id")
        items += [{"at": h["at"], "source": "registry", "kind": h["kind"], "actor_id": h["actor_id"],
                   "ref": {"event_id": h["id"], **{k: v for k, v in h["data"].items() if k not in ("owners", "statement")}}}
                  for h in views.history(db, t, viewer_id)]
        for r in db.query(IPTerms).filter(IPTerms.title_id == t.id):
            items.append(_seal_entry(db, r.seal_id, "seal", {"terms_id": r.id, "version": r.version}))
        items += _ledger(db, t.meta or {}, t.created_by, viewer_id)
        if inside:
            items += _vault(db, t.meta or {}, t.created_by)
        idea = False
    else:
        rec = db.get(IPRecord, item_id)
        if rec is None:
            return []
        inside, idea = viewer_id == CREATOR_VIEW or is_party(rec, viewer_id), rec.kind == "idea"
        items += _versions(db, rec, "record_id")
        items.append({"at": rec.created_at.isoformat(), "source": "registry", "kind": "record_registered",
                      "actor_id": rec.owner_id, "ref": {"record_id": rec.id}})
        items += _ledger(db, rec.meta or {}, rec.owner_id, viewer_id)
        if inside:
            items += [{"at": e.created_at.isoformat(), "source": "registry", "kind": e.kind, "actor_id": e.actor_id, "ref": e.data or {}}
                      for e in db.query(IPEvent).filter(IPEvent.title_id == rec.id)]
            items += _vault(db, rec.meta or {}, rec.owner_id)
    out = [i for i in items if i]
    if not inside:
        out = [{k: v for k, v in i.items() if k != "seal_id" and not (idea and k == "sha256")} for i in out]
    return sorted(out, key=lambda i: (i["at"], i["source"], i["kind"]))


def named_trail(db: Session, item_id: str, viewer_id: str) -> dict:
    trail = trail_for(db, item_id, viewer_id)
    ids = {i.get("actor_id") for i in trail} | {(i.get("ref") or {}).get(k) for i in trail for k in ("from_owner", "to_owner")}
    return {"trail": trail, "people": people.names(db, ids), "statement": TRAIL_STATEMENT}


def export_trail(db: Session, item_id: str, viewer_id: str | None = CREATOR_VIEW) -> dict:
    trail = trail_for(db, item_id, viewer_id)
    seal_ids = dict.fromkeys(e["seal_id"] for e in trail if e.get("seal_id"))
    return {"format": "agora-ip-trail/v1", "exported_at": utcnow().isoformat(), "item_id": item_id,
            "statement": TRAIL_STATEMENT, "trail": trail, "proofs": {s: b for s in seal_ids if (b := optional.proof(db, s))},
            "how_to_verify": "Each seal proof bundle verifies offline with Agora's seal verify.py."}
