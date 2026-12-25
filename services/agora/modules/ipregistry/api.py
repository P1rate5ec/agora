"""Functions other modules may call. Every dict carries `statement`: evidence, not a patent or registration."""
from __future__ import annotations

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from . import changes as _changes
from . import licensing as _licensing
from . import people as _people
from . import service, versions
from . import terms as _terms
from . import titles as _titles
from . import trail as _trail
from . import views as _views
from .models import IPEvent, IPPerson, IPRecord, IPTitle, IPVersion

LICENCE_CATALOGUE = _terms.LICENCE_CATALOGUE
TITLE_STATEMENT = _titles.TITLE_STATEMENT

STATEMENT = service.STATEMENT


def register(db: Session, owner_id: str, kind: str, title: str, sha256_hex: str, license: str,
             contributors: list[dict] | None, meta: dict | None = None) -> dict:
    """Create a sealed record. `meta` may carry description, visibility (private|group|public), group_id,
    license_text (for license "custom"), ledger_subject_kind/ledger_subject_id; the rest is stored as-is.
    Raises ValueError (bad input) or PermissionError (group visibility without membership)."""
    return service.to_dict(db, service.register(db, owner_id, kind, title, sha256_hex, license, contributors, meta))


def get_record(db: Session, record_id: str, viewer_id: str | None = None) -> dict | None:
    """A record this viewer may see. A Title id works too, in the same shape (a Deal Card may name either)."""
    rec = db.get(IPRecord, record_id)
    if rec is None:
        return _title_as_record(db, record_id, viewer_id)
    return service.to_dict(db, rec, viewer_id=viewer_id) if service.can_view(db, rec, viewer_id) else None


def _title_as_record(db: Session, title_id: str, viewer_id: str | None) -> dict | None:
    t = db.get(IPTitle, title_id)
    if t is None or not _titles.can_view(db, t, viewer_id):
        return None
    d = _views.title_dict(db, t, viewer_id)
    terms = d["terms"] or {}
    return {**{k: d[k] for k in ("id", "title", "sha256", "seal_id", "visibility", "group_id", "created_at", "statement")},
            "kind": t.item_kind, "owner_id": t.created_by, "description": "", "license": terms.get("licence_key"),
            "license_name": terms.get("licence_name"), "license_text": terms.get("custom_text"), "contributors": [],
            "timestamp": None, "is_title": True, "status": t.status}


def records_for_hash(db: Session, sha256_hex: str, viewer_id: str | None = None) -> list[dict]:
    """Records with this file as their newest or an earlier version."""
    sha = sha256_hex.lower()
    ids = versions.items_with_hash(db, sha)
    rows = db.execute(select(IPRecord).where(or_(IPRecord.sha256 == sha, IPRecord.id.in_(ids)))).scalars()
    out = []
    for r in rows:
        if service.can_view(db, r, viewer_id):
            d = service.to_dict(db, r, viewer_id=viewer_id)
            if d["sha256"] is not None:  # an idea's fingerprint cannot be tested against from outside
                out.append(d)
    return out


def export_bundle(db: Session, record_id: str) -> dict | None:
    rec = db.get(IPRecord, record_id)
    return service.export_bundle(db, rec) if rec else None


def export_user_data(db: Session, user_id: str) -> dict:
    owned = db.execute(select(IPRecord).where(IPRecord.owner_id == user_id)).scalars().all()
    named = db.execute(select(IPRecord).where(IPRecord.id.in_(_people.items_of(db, user_id, "record", ("contributor",))),
                                              IPRecord.owner_id != user_id)).scalars().all()
    titles = db.execute(select(IPTitle).where(IPTitle.id.in_(_people.items_of(db, user_id, "title")))).scalars().all()
    said = db.execute(select(IPEvent).where(IPEvent.actor_id == user_id, IPEvent.kind.in_(("disputed", "objection")))).scalars()
    return {"statement": STATEMENT, "records": [service.to_dict(db, r) for r in owned],
            "contributor_on": [service.to_dict(db, r, viewer_id=user_id) for r in named],
            "titles": [_views.title_dict(db, t, user_id) for t in titles],
            "objections": [{"title_id": e.title_id, "at": e.created_at.isoformat(), "statement": (e.data or {}).get("statement", "")}
                           for e in said]}


def delete_user_data(db: Session, user_id: str) -> None:
    """Delete own records (the bare seal hash stays in the seal log); remove the user from others' contributor
    lists, keeping the role with name "(deleted account)" so the record stays truthful about a contribution."""
    gone = _people.GONE
    listed = _people.items_of(db, user_id, "record")
    title_ids = _people.items_of(db, user_id, "title")
    for r in db.execute(select(IPRecord).where(IPRecord.owner_id == user_id)).scalars().all():
        service.remove(db, r)
    for r in db.execute(select(IPRecord).where(IPRecord.id.in_(listed))).scalars():
        r.contributors = [{**c, "user_id": None, "name": gone, "state": "named"} if c.get("user_id") == user_id else c
                          for c in r.contributors or []]
    # Titles: claims by others stay truthful; the person is anonymised, shares stay with "(deleted account)".
    for t in db.execute(select(IPTitle).where(IPTitle.id.in_(title_ids))).scalars():
        signed = user_id in (t.cosigned_by or [])
        t.owners = [{**o, "user_id": None, "name": gone, **({} if signed else {"never_confirmed": True})}
                    if o.get("user_id") == user_id else o for o in t.owners or []]
        t.cosigned_by = [u for u in t.cosigned_by or [] if u != user_id]
        t.meta = {**(t.meta or {}), "contributor_ids": [c for c in (t.meta or {}).get("contributor_ids", []) if c != user_id]}
        if t.created_by == user_id:
            t.created_by = gone
    for t in db.execute(select(IPTitle).where(IPTitle.status == "disputed")).scalars():
        left = [d for d in _titles.open_disputes(t) if d["by"] != user_id]  # nobody can withdraw theirs any more
        if len(left) != len(_titles.open_disputes(t)):
            t.meta = {**(t.meta or {}), "open_disputes": left}
            _titles.recompute_status(t)
    for ev in db.execute(select(IPEvent).where(IPEvent.actor_id == user_id)).scalars():
        ev.actor_id, ev.data = None, {k: v for k, v in (ev.data or {}).items() if k != "statement"}
    for v in db.execute(select(IPVersion).where(IPVersion.created_by == user_id)).scalars():
        v.created_by, v.note = None, ""
    _changes.forget_user(db, user_id)
    db.execute(delete(IPPerson).where(IPPerson.user_id == user_id))
    db.flush()


def on_dispute_resolved(db: Session, title_id: str, dispute_id: str, resolved: bool, outcome: str) -> None:
    t = db.get(IPTitle, title_id)
    if t is None or not any(d["dispute_id"] == dispute_id for d in _titles.open_disputes(t)):
        return
    if resolved:
        _titles.close_dispute(db, t, dispute_id=dispute_id, outcome=outcome)
    else:  # no agreement: it stays disputed, and the page says the process is over
        _titles._event(db, t.id, "dispute_unresolved", None, {"outcome": outcome})


# ---- Title / Terms / Trail (wave 2). Every result carries a statement: claims, not ownership. ----

def create_title(db: Session, created_by: str, item_kind: str, title: str, sha256_hex: str,
                 owners: list[dict] | None = None, group_id: str | None = None, meta: dict | None = None) -> dict:
    """Register a Title (dataset|model|code|analysis). owners [{user_id|None, name, share_bps, basis}] must sum to
    exactly 10000. With group_id and owners=None, defaults come from the group's active rulebook. meta may carry
    contributor_ids (must co-sign), ownership_basis, ledger_subject_id/_kind, vault_entry_ids, visibility."""
    return _views.title_dict(db, _titles.create_title(db, created_by, item_kind, title, sha256_hex, owners, group_id, meta))


def get_title(db: Session, item_id: str, viewer_id: str | None = None) -> dict | None:
    """Title page; with viewer_id visibility is enforced, without it the caller has checked access."""
    t = db.get(IPTitle, item_id)
    if t is None or (viewer_id is not None and not _titles.can_view(db, t, viewer_id)):
        return None
    return _views.title_dict(db, t, _views.CREATOR_VIEW if viewer_id is None else viewer_id)


def cosign_title(db: Session, item_id: str, user_id: str) -> dict:
    return _views.title_dict(db, _titles.cosign(db, _must(db, item_id), user_id))


def dispute_title(db: Session, item_id: str, user_id: str, statement: str) -> dict:
    return _views.title_dict(db, _titles.dispute(db, _must(db, item_id), user_id, statement))


def add_derived_from(db: Session, item_id: str, actor_id: str, parent_item_id: str | None = None,
                     external: dict | None = None, licence: str | None = None, evidence: list | None = None,
                     consent_ref: str | None = None) -> dict:
    return _licensing.edge_dict(_licensing.add_edge(db, _must(db, item_id), actor_id, parent_item_id, external, licence,
                                              evidence, consent_ref))


def provenance(db: Session, item_id: str) -> list[dict]:
    """Direct derived_from edges of a title (parents are Title ids or external sources)."""
    return [_licensing.edge_dict(e) for e in _licensing.edges_of(db, item_id)]


def attach_terms(db: Session, item_id: str, actor_id: str, licence_key: str, field_of_use: str | None = None,
                 expires_on: str | None = None, custom_text: str | None = None, declared: dict | None = None) -> dict:
    """Attach (or replace, versioned) the active licence. Raises ValueError for unknown keys / missing fields."""
    return _licensing.terms_dict(_licensing.attach_terms(db, _must(db, item_id), actor_id, licence_key, field_of_use,
                                                   expires_on, custom_text, declared))  # type: ignore[return-value]


def active_terms(db: Session, item_id: str) -> dict | None:
    return _licensing.terms_dict(_licensing.active_terms(db, item_id))


def record_transfer(db: Session, item_id: str, from_owner: str, to_owner: str, deal_id: str, terms_id: str | None,
                    share_bps: int | None = None) -> dict:
    """Escrow calls this when a deal completes: from_owner's share moves to to_owner; the terms travel. `share_bps`:
    exactly this part of the whole title (1 to 10000), never more than from_owner holds; None: all of it. For a plain
    record (who made what, which no sale changes) the deal is noted and the buyer may see the record. Calling it again
    for the same deal changes nothing. ValueError when the seller has no share or less than that, or the title is disputed."""
    rec = db.get(IPRecord, item_id)
    if rec is not None:
        if share_bps is not None:
            raise ValueError("a record names who made something; only a title has shares that can change hands")
        return _licensed_record(db, rec, from_owner, to_owner, deal_id)
    ev = _titles.record_transfer(db, _must(db, item_id), from_owner, to_owner, deal_id, terms_id, share_bps)
    return {"event_id": ev.id, "title_id": item_id, **ev.data, "statement": TITLE_STATEMENT}


def _licensed_record(db: Session, rec: IPRecord, seller: str, buyer: str, deal_id: str) -> dict:
    if rec.owner_id != seller:
        raise ValueError("from_owner is not the owner of this record")
    old = next((e for e in db.execute(select(IPEvent).where(IPEvent.title_id == rec.id, IPEvent.kind == "licensed")).scalars()
                if (e.data or {}).get("deal_id") == deal_id), None)
    ev = old or service.log_event(db, rec.id, "licensed", seller, {"to_owner": buyer, "deal_id": deal_id, "licence": rec.license})
    if not _people.is_licensee(db, rec.id, buyer):
        db.add(IPPerson(item_id=rec.id, item_type="record", user_id=buyer, role="licensee"))
        db.flush()
    return {"event_id": ev.id, "record_id": rec.id, **ev.data, "statement": STATEMENT}


def terms_conflicts(parent_terms: dict | None, intended_use: dict | str) -> list[str]:
    """Conflict codes between upstream terms and an intended use (see terms.terms_conflicts)."""
    return _terms.terms_conflicts(parent_terms, intended_use)


def trail_for(db: Session, item_id: str, viewer_id: str | None = _trail.CREATOR_VIEW) -> list[dict]:
    """Unified timeline for a Title or legacy record id: seals, ledger, vault timestamps, registry events."""
    return _trail.trail_for(db, item_id, viewer_id)


def export_trail(db: Session, item_id: str, viewer_id: str | None = _trail.CREATOR_VIEW) -> dict:
    return _trail.export_trail(db, item_id, viewer_id)


def _must(db: Session, item_id: str) -> IPTitle:
    t = db.get(IPTitle, item_id)
    if t is None:
        raise ValueError("title not found")
    return t


def licence_properties(licence_key: str, field_of_use: str | None = None, expires_on: str | None = None) -> dict:
    """Machine-readable properties of a catalogue licence (ValueError for unknown keys)."""
    return _terms.properties_for(licence_key, field_of_use, expires_on)


def normalize_use(intended_use: dict | str) -> dict:
    """{purpose: research|commercial|redistribution, field, on (YYYY-MM-DD), derivative} (ValueError if bad)."""
    return _terms.normalize_use(intended_use)
