"""What a title page shows to whom. Listed people and the group see everything; everybody else sees a public page that
names only people who confirmed, and no references into deals, disputes, groups, vaults, consent records or evidence."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import people, versions
from . import titles as TT
from .licensing import active_terms, edge_dict, edges_of, terms_dict
from .models import IPTitle
from .service import CREATOR_VIEW

PUBLIC_EVENTS = {"created": (), "version_added": ("version",), "terms_attached": ("version", "licence_key"),
                 "transfer": ("share_bps",), "disputed": (), "dispute_closed": ("outcome",), "owners_changed": ()}
HIDDEN = {"user_id": None, "name": "Someone who has not confirmed yet", "display_name": "Someone who has not confirmed yet"}


def status_label(t: IPTitle) -> str:
    named_only = sum(1 for o in t.owners or [] if not o.get("user_id"))
    if t.status == "confirmed" and named_only:
        return (f"co-signed by all listed owners and contributors on Agora; {named_only} listed by name only "
                "did not confirm anything here")
    return {"asserted": "asserted, not confirmed", "confirmed": "co-signed by all listed owners and contributors",
            "disputed": "disputed"}[t.status]


def _parent(db: Session, parent_id: str | None, viewer_id: str | None) -> dict[str, Any]:
    p = db.get(IPTitle, parent_id) if parent_id else None
    if p is None:
        return {"parent": None}
    visible = viewer_id == CREATOR_VIEW or TT.can_view(db, p, viewer_id)
    return {"parent": {"title": p.title if visible else "A private item on Agora", "item_kind": p.item_kind, "visible": visible}}


def _edge(db: Session, e: Any, viewer_id: str | None, insider: bool) -> dict[str, Any]:
    d = {**edge_dict(e), **_parent(db, e.parent_title_id, viewer_id), "has_consent_record": bool(e.consent_ref),
         "has_evidence": bool(e.evidence)}
    if d["parent"] and not d["parent"]["visible"]:
        d["parent_title_id"] = None
    if not insider:
        d.update(consent_ref=None, evidence=[], added_by=None)
    return d


def title_dict(db: Session, t: IPTitle, viewer_id: str | None = CREATOR_VIEW) -> dict[str, Any]:
    insider = viewer_id == CREATOR_VIEW or TT.is_insider(db, t, viewer_id)
    need, signed = TT.required_cosigners(t), set(t.cosigned_by or [])
    awaiting = sorted(need - signed)
    named = people.names(db, {t.created_by, *need})
    owners = []
    for o in t.owners or []:
        uid = o.get("user_id")
        row = {**o, "display_name": named.get(uid, "") if uid else o["name"],
               "state": "named" if not uid else "confirmed" if uid in signed else "waiting"}
        owners.append(row if insider or row["state"] != "waiting" else {**row, **HIDDEN, "basis": ""})
        if not insider and uid and row["state"] == "confirmed":
            owners[-1]["name"] = row["display_name"]
    versions_ = versions.as_list(db, t)
    out = {"id": t.id, "item_kind": t.item_kind, "title": t.title, "sha256": t.sha256, "seal_id": t.seal_id if insider else None,
           "visibility": TT.visibility_of(t), "group_id": t.group_id if insider else None,
           "created_by": t.created_by, "created_by_name": named.get(t.created_by, "Former member"), "owners": owners,
           "ownership_basis": t.ownership_basis,
           "contributor_ids": (t.meta or {}).get("contributor_ids", []) if insider else
           [c for c in (t.meta or {}).get("contributor_ids", []) if c in signed],
           "rulebook": (t.meta or {}).get("rulebook") if insider else None,
           "status": t.status, "status_label": status_label(t), "cosigned_by": t.cosigned_by or [],
           "awaiting_cosign": awaiting if insider else [], "awaiting_count": len(awaiting),
           "dispute_id": t.dispute_id if insider else None,
           "derived_from": [_edge(db, e, viewer_id, insider) for e in edges_of(db, t.id)],
           "terms": terms_dict(active_terms(db, t.id)), "transfers": history(db, t, viewer_id, ("transfer",)),
           "version": versions_[-1]["version"], "versions": versions_ if insider else
           [{**v, "seal_id": None, "note": ""} for v in versions_],
           "created_at": t.created_at.isoformat(), "statement": TT.TITLE_STATEMENT}
    out["people"] = {k: v for k, v in named.items() if insider or k in signed or k == t.created_by}
    if viewer_id != CREATOR_VIEW:
        me = viewer_id or ""
        party = TT.is_party(t, me)
        out.update(is_party=party, is_owner=TT.is_owner(t, me), is_creator=t.created_by == me,
                   my_answer_needed=me in need and me not in signed, i_am_listed=me in need,
                   i_object=any(d["by"] == me for d in TT.open_disputes(t)),
                   patent_safe=bool((t.meta or {}).get("patent_safe")) if party else False)
    return out


def _no_private_parent(db: Session, h: dict[str, Any], viewer_id: str | None) -> dict[str, Any]:
    """A source this viewer may not open is not named by id in the history either."""
    pid = h["data"].get("parent_title_id")
    parent = db.get(IPTitle, pid) if pid and viewer_id != CREATOR_VIEW else None
    if parent is None or TT.can_view(db, parent, viewer_id):
        return h
    return {**h, "data": {**h["data"], "parent_title_id": None}}


def history(db: Session, t: IPTitle, viewer_id: str | None, kinds: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    """Listed people see who said what; the group sees events without the words of an objection; outsiders see a short
    public list without references."""
    rows = [_no_private_parent(db, h, viewer_id) for h in TT.history(db, t.id, kinds)]
    if viewer_id == CREATOR_VIEW or TT.is_party(t, viewer_id):
        return rows
    signed = set(t.cosigned_by or []) | {t.created_by}
    out = []
    if TT.is_insider(db, t, viewer_id):
        return [{**h, "data": {k: v for k, v in h["data"].items() if k != "statement"}} for h in rows if h["kind"] != "objection"]
    for h in rows:
        if h["kind"] in PUBLIC_EVENTS:
            data = {k: v for k, v in h["data"].items() if k in PUBLIC_EVENTS[h["kind"]]}
            actor = h["actor_id"] if h["actor_id"] in signed and h["kind"] not in ("disputed", "dispute_closed") else None
            out.append({**h, "actor_id": actor, "data": data})
    return out
