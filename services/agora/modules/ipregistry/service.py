"""IP registry, Trail layer: sealed, timestamped records of who made what and when."""
from __future__ import annotations

import re

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import Conflict
from agora.core.groups import is_member
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import optional, people, versions
from .models import IPEvent, IPRecord

STATEMENT = ("This record is evidence of who made what and when (a content fingerprint with a timestamp). "
             "It is not a patent, not an official copyright registration, and not legal advice.")
DISCLOSURE_WARNING = ("Making something public can end the chance of a patent on it, in many countries at once and for good. "
                      "Taking it back to private later does not undo that. If a patent is possible, talk to a patent "
                      "attorney or your institution before you publish. This is a general note, not legal advice.")
KINDS = ("idea", "dataset", "code", "result")
LICENSES = {
    "CC-BY-4.0": "Creative Commons Attribution 4.0 International",
    "CC0-1.0": "Creative Commons Zero 1.0 Universal (public domain dedication)",
    "MIT": "MIT License",
    "Apache-2.0": "Apache License 2.0",
    "custom": "Custom terms (see license_text)",
}
LICENSE_ALIASES = {"CC-BY": "CC-BY-4.0", "CC0": "CC0-1.0", "APACHE": "Apache-2.0", "APACHE2": "Apache-2.0"}
VISIBILITY = ("private", "group", "public")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
MAX_RECORDS = 5000  # per member


def normalize_license(lic: str) -> str:
    lic = (lic or "").strip()
    lic = LICENSE_ALIASES.get(lic.upper(), lic)
    if lic not in LICENSES:
        raise ValueError(f"license must be one of {', '.join(LICENSES)}")
    return lic


def normalize_contributors(contributors: list[dict] | None, owner_id: str | None = None, before: list[dict] | None = None) -> list[dict]:
    """`state`: confirmed (said so themselves) | waiting (a member, asked) | named (no account, or closed since)."""
    was = {c["user_id"]: c.get("state") for c in before or [] if c.get("user_id")}
    out, seen = [], set()
    for c in contributors or []:
        name = str(c.get("name") or "").strip()[:200]
        uid = str(c["user_id"]) if c.get("user_id") else None
        if not name and not uid:
            raise ValueError("each contributor needs a name or user_id")
        key = uid or f"name:{name.lower()}"
        if key in seen:
            raise ValueError("the same contributor is listed twice")
        seen.add(key)
        state = "named" if not uid else "confirmed" if uid == owner_id else was.get(uid) or "waiting"
        out.append({"user_id": uid, "name": name, "state": state,
                    "roles": [str(r)[:64] for r in (c.get("roles") or [])][:20],
                    "ledger_contribution_ids": [str(x) for x in (c.get("ledger_contribution_ids") or [])][:200]})
    return out


def disclosure_check(visibility: str, acknowledged: bool | None) -> None:
    """Before anything becomes public (the item, or new words on a public one) the person says that they read the note
    about patents. No answer is not a yes."""
    if visibility == "public" and acknowledged is not True:
        raise Conflict(DISCLOSURE_WARNING)


def register(db: Session, owner_id: str, kind: str, title: str, sha256_hex: str, license: str,
             contributors: list[dict] | None, meta: dict | None = None, description: str = "",
             visibility: str = "private", group_id: str | None = None, license_text: str | None = None) -> IPRecord:
    meta = dict(meta or {})
    description = description or str(meta.pop("description", "") or "")
    visibility = meta.pop("visibility", None) or visibility
    group_id = meta.pop("group_id", None) or group_id
    license_text = meta.pop("license_text", None) or license_text
    sha256_hex = (sha256_hex or "").lower()
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if not title.strip():
        raise ValueError("title is required")
    if not HEX64.match(sha256_hex):
        raise ValueError("sha256 must be 64 hex characters")
    lic = normalize_license(license)
    if lic == "custom" and not (license_text or "").strip():
        raise ValueError("custom license needs license_text")
    _check_visibility(db, owner_id, visibility, group_id)
    if "vault_entry_ids" in meta:
        meta["vault_entry_ids"] = own_vault_entry_ids(db, owner_id, meta["vault_entry_ids"])
    if visibility == "public":
        optional.check_public_text(title, description, license_text)
    if (db.scalar(select(func.count()).select_from(IPRecord).where(IPRecord.owner_id == owner_id)) or 0) >= MAX_RECORDS:
        raise Conflict("you have too many registered items; delete some first")
    rec = IPRecord(owner_id=owner_id, kind=kind, title=title.strip()[:300], description=description[:20000],
                   sha256=sha256_hex, license=lic, license_text=license_text if lic == "custom" else None,
                   contributors=normalize_contributors(contributors, owner_id), visibility=visibility,
                   group_id=group_id, meta=meta)
    db.add(rec)
    db.flush()
    rec.seal_id = optional.seal_hash(db, owner_id, sha256_hex, f"ip_{kind}", {"ipregistry_record_id": rec.id, "title": rec.title})
    versions.first(db, rec, owner_id)
    people.sync(db, rec)
    _ask_contributors(db, rec, set())
    events.publish(db, "ipregistry.registered", {"record_id": rec.id, "owner_id": owner_id, "kind": kind,
                                                 "visibility": visibility, "seal_id": rec.seal_id})
    return rec


def _check_visibility(db: Session, owner_id: str, visibility: str, group_id: str | None) -> None:
    if visibility not in VISIBILITY:
        raise ValueError("visibility must be private, group or public")
    if visibility == "group" and (not group_id or not is_member(db, group_id, owner_id)):
        raise PermissionError("group visibility needs a group you belong to")


def _ask_contributors(db: Session, rec: IPRecord, already: set[str]) -> None:
    for c in rec.contributors or []:
        if c.get("state") == "waiting" and c["user_id"] not in already:
            notify(db, c["user_id"], "ipregistry.contributor_added", "Someone listed you as a contributor",
                   "Say if that is right. Until you do, your name is not shown to others.", {"record_id": rec.id})


def edit(db: Session, rec: IPRecord, title: str | None = None, description: str | None = None, license: str | None = None,
         license_text: str | None = None, contributors: list[dict] | None = None, patent_safe: bool | None = None,
         acknowledged: bool | None = None) -> IPRecord:
    """Everything but the fingerprint, which is what was timestamped (a new file is a new version)."""
    was = (rec.title, rec.description, rec.license_text)
    if title is not None:
        if not title.strip():
            raise ValueError("title is required")
        rec.title = title.strip()[:300]
    if description is not None:
        rec.description = description[:20000]
    if license is not None or license_text is not None:
        lic = normalize_license(license) if license is not None else rec.license
        text = license_text if license_text is not None else rec.license_text
        if lic == "custom" and not (text or "").strip():
            raise ValueError("custom license needs license_text")
        if (lic, text if lic == "custom" else None) != (rec.license, rec.license_text):
            log_event(db, rec.id, "licence_changed", rec.owner_id, {"from": rec.license, "to": lic})
        rec.license, rec.license_text = lic, text if lic == "custom" else None
    if contributors is not None:
        already = {c["user_id"] for c in rec.contributors or [] if c.get("user_id")}
        rec.contributors = normalize_contributors(contributors, rec.owner_id, rec.contributors)
        people.sync(db, rec)
        _ask_contributors(db, rec, already)
    if patent_safe is not None:
        rec.meta = {**(rec.meta or {}), "patent_safe": patent_safe}
    if rec.visibility == "public":
        if (rec.title, rec.description, rec.license_text or "") != (*was[:2], was[2] or ""):
            disclosure_check("public", acknowledged)
        optional.check_public_text(rec.title, rec.description, rec.license_text)
    db.flush()
    return rec


def set_visibility(db: Session, rec: IPRecord, visibility: str, group_id: str | None, acknowledged: bool | None) -> IPRecord:
    gid = group_id or rec.group_id
    _check_visibility(db, rec.owner_id, visibility, gid)
    if visibility == "public" and rec.visibility != "public":
        disclosure_check(visibility, acknowledged)
        optional.check_public_text(rec.title, rec.description, rec.license_text)
    if visibility != rec.visibility:
        log_event(db, rec.id, "visibility_changed", rec.owner_id, {"to": visibility})
    rec.visibility, rec.group_id = visibility, gid
    db.flush()
    return rec


def answer(db: Session, rec: IPRecord, user_id: str, yes: bool) -> IPRecord:
    """A listed contributor says "yes, that was me" or takes their name off (also later on)."""
    mine = next((c for c in rec.contributors or [] if c.get("user_id") == user_id), None)
    if mine is None or user_id == rec.owner_id:
        raise PermissionError("only someone listed as a contributor can answer")
    if yes and mine.get("state") == "confirmed":
        return rec
    rec.contributors = [{**c, "state": "confirmed"} if c is mine else c for c in rec.contributors if yes or c is not mine]
    people.sync(db, rec)
    log_event(db, rec.id, "contributor_confirmed" if yes else "contributor_left", user_id)
    notify(db, rec.owner_id, "ipregistry.contributor_answered",
           "A contributor confirmed" if yes else "A contributor took their name off", rec.title, {"record_id": rec.id})
    db.flush()
    return rec


def remove(db: Session, rec: IPRecord) -> None:
    """The record goes; the bare fingerprint stays in the seal log (append-only)."""
    for row in versions.rows(db, rec.id):
        db.delete(row)
    for ev in db.execute(select(IPEvent).where(IPEvent.title_id == rec.id)).scalars():
        db.delete(ev)
    people.forget_item(db, rec.id)
    db.delete(rec)
    db.flush()


def log_event(db: Session, item_id: str, kind: str, actor_id: str | None, data: dict | None = None) -> IPEvent:
    ev = IPEvent(title_id=item_id, kind=kind, actor_id=actor_id, data=data or {})
    db.add(ev)
    db.flush()
    return ev


def is_party(rec: IPRecord, user_id: str | None) -> bool:
    return user_id is not None and (user_id == rec.owner_id or any(c.get("user_id") == user_id for c in rec.contributors or []))


def can_view(db: Session, rec: IPRecord, user_id: str | None) -> bool:
    if is_party(rec, user_id):
        return True
    if user_id and rec.visibility in ("group", "public") and rec.group_id and is_member(db, rec.group_id, user_id):
        return True
    if rec.visibility == "public":
        return not optional.hidden_owner(db, rec.owner_id, user_id)
    return user_id is not None and people.is_licensee(db, rec.id, user_id)


def public_page(db: Session, viewer_id: str, q: str, kind: str | None, license: str | None, limit: int, offset: int) -> list[IPRecord]:
    stmt = select(IPRecord).where(IPRecord.visibility == "public")
    if kind:
        stmt = stmt.where(IPRecord.kind == kind)
    if license:
        stmt = stmt.where(IPRecord.license == license)
    for word in q.split()[:8]:
        stmt = stmt.where(or_(IPRecord.title.icontains(word, autoescape=True), IPRecord.description.icontains(word, autoescape=True)))
    rows = db.execute(stmt.order_by(IPRecord.created_at.desc(), IPRecord.id).limit(2000)).scalars()
    hidden: dict[str, bool] = {}
    out = []
    for r in rows:
        if r.owner_id not in hidden:
            hidden[r.owner_id] = optional.hidden_owner(db, r.owner_id, viewer_id)
        if not hidden[r.owner_id]:
            out.append(r)
        if len(out) >= offset + limit:
            break
    return out[offset:]


def own_vault_entry_ids(db: Session, user_id: str, entry_ids: list | None) -> list[str]:
    """The ids, checked: every vault entry cited as evidence must belong to `user_id`. A share (view-only) does not
    count. Unknown and foreign ids give the same error, so nothing about another user's entry is revealed."""
    ids = list(dict.fromkeys(str(i) for i in entry_ids or []))[:200]
    if not ids:
        return []
    try:
        from agora.modules.vault import api as vault_api

        if any(vault_api.entry_owner_id(db, i) != user_id for i in ids):
            raise PermissionError("vault_entry_ids must be your own vault entries")
    except optional.OFF:
        return []
    return ids


CREATOR_VIEW = "\x00creator"  # sentinel viewer: the item's creator (their own exports)


def ledger_visible_to(db: Session, entries: list[dict], user_id: str | None,
                      viewer_id: str | None = CREATOR_VIEW) -> list[dict]:
    """Only ledger entries of groups `user_id` (the item's creator) belongs to: a subject id is not a permission.
    And only for a viewer who is in that group too: making an item public never publishes the group's ledger
    (W3-DEF-2). `viewer_id` None is a signed-out or unknown viewer and sees none."""
    if viewer_id == CREATOR_VIEW:
        viewer_id = user_id
    ok: dict[tuple[str, str], bool] = {}

    def member(gid: str, uid: str) -> bool:
        return ok.setdefault((gid, uid), is_member(db, gid, uid))

    out = []
    for e in entries:
        gid = e.get("group_id")
        if gid and user_id and viewer_id and member(gid, user_id) and member(gid, viewer_id):
            out.append(e)
    return out


def ledger_entries(db: Session, rec: IPRecord, viewer_id: str | None = CREATOR_VIEW) -> list[dict]:
    subject_id = (rec.meta or {}).get("ledger_subject_id")
    if not subject_id:
        return []
    entries = optional.ledger_entries(db, (rec.meta or {}).get("ledger_subject_kind", "project"), subject_id)
    entries = ledger_visible_to(db, entries, rec.owner_id, viewer_id)
    wanted = {i for c in rec.contributors or [] for i in c.get("ledger_contribution_ids") or []}
    return [e for e in entries if not wanted or e.get("id") in wanted]


def _contributors(db: Session, rec: IPRecord, party: bool) -> tuple[list[dict], int]:
    """People who have not confirmed are shown to the parties only: being listed is a claim by the owner."""
    named = people.names(db, [c.get("user_id") for c in rec.contributors or []])
    out, waiting = [], 0
    for c in rec.contributors or []:
        state = c.get("state") or ("waiting" if c.get("user_id") else "named")
        waiting += state == "waiting"
        if party or state != "waiting":
            row = {**c, "state": state, "display_name": named.get(c.get("user_id") or "") or c["name"]}
            if not party:
                row.update(name=row["display_name"], ledger_contribution_ids=[])
            out.append(row)
    return out, waiting


def to_dict(db: Session, rec: IPRecord, include_ledger: bool = False,
            viewer_id: str | None = CREATOR_VIEW) -> dict:
    party = viewer_id == CREATOR_VIEW or is_party(rec, viewer_id)
    seal = optional.get_seal(db, rec.seal_id)
    contributors, waiting = _contributors(db, rec, party)
    # The fingerprint of an idea may be guessable (a sentence, an answer): only the people on the record see it.
    hide_hash = rec.kind == "idea" and not party
    stamp = seal["timestamp"] if seal else None
    if hide_hash and stamp:
        stamp = {k: v for k, v in stamp.items() if k in ("at", "methods")}
    d = {"id": rec.id, "owner_id": rec.owner_id, "owner_name": people.names(db, [rec.owner_id]).get(rec.owner_id, ""),
         "kind": rec.kind, "title": rec.title, "description": rec.description,
         "sha256": None if hide_hash else rec.sha256, "seal_id": rec.seal_id if party else None, "timestamp": stamp,
         "license": rec.license, "license_name": LICENSES[rec.license], "license_text": rec.license_text,
         "contributors": contributors, "waiting_contributors": waiting, "visibility": rec.visibility,
         "group_id": rec.group_id if party or (viewer_id and rec.group_id and is_member(db, rec.group_id, viewer_id)) else None,
         "patent_safe": bool((rec.meta or {}).get("patent_safe")) if party else False,
         "version": len(versions.rows(db, rec.id)) or 1, "created_at": rec.created_at.isoformat(), "statement": STATEMENT}
    if viewer_id != CREATOR_VIEW:
        mine = next((c for c in contributors if c.get("user_id") == viewer_id), None)
        d["is_owner"] = rec.owner_id == viewer_id
        d["my_answer_needed"] = bool(mine and mine["state"] == "waiting")
        d["can_export"] = party
    if party:
        d["versions"] = versions.as_list(db, rec)
    if include_ledger:
        d["ledger_contributions"] = ledger_entries(db, rec, viewer_id)
    return d


def export_bundle(db: Session, rec: IPRecord, viewer_id: str | None = CREATOR_VIEW) -> dict:
    earlier = [v for v in versions.rows(db, rec.id) if v.seal_id and v.seal_id != rec.seal_id]
    return {
        "format": "agora-ip-record/v1",
        "exported_at": utcnow().isoformat(),
        "statement": STATEMENT,
        "purpose": "Prepared for review by a patent attorney or other adviser. Agora does not file anything.",
        "record": to_dict(db, rec, include_ledger=True, viewer_id=viewer_id),
        "proof": optional.proof(db, rec.seal_id),
        "earlier_proofs": [{"version": v.version, "proof": optional.proof(db, v.seal_id)} for v in earlier],
        "how_to_verify": "Compute SHA-256 of the original file and compare with record.sha256; then verify the "
                         "proof bundle offline with Agora's seal verify.py (standard library only).",
    }
