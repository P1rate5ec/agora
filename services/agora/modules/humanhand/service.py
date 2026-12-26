"""Human Hand Record: what the humans contributed to AI-assisted work, with evidence references, sealed."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.groups import get_group, groups_of, is_member, membership
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify
from agora.core.release_gate import FeatureUnavailable

from . import access
from .models import HHAIUse, HHEntry, HHRecord

STATEMENT = ("This record collects what members declared about human and AI contributions, with references to "
             "timestamps and ledger entries. It is evidence only. It is not legal advice, not a patent, and not an "
             "official copyright registration. Inventorship and authorship are legal or editorial determinations "
             "made by a patent attorney, a court or a journal, not by Agora. It cannot override the rights of a "
             "university, employer or funder. It may be disclosed in legal proceedings.")
CATEGORIES = {
    "conception": "Conception of the problem or idea",
    "experimental_design": "Experimental or study design",
    "key_decision": "Key decision",
    "ai_output_selection": "Selection or rejection of AI outputs",
    "interpretation": "Interpretation of results",
    "writing_editing": "Writing and editing",
    "correction": "Correction of an AI agent",
}
EVIDENCE_TYPES = ("ledger", "seal", "vault", "chat", "ipregistry", "agents_audit", "file", "other")
MAX_ENTRIES, MAX_AI_USES = 200, 100
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def clean_evidence(evidence: list[dict] | None) -> list[dict]:
    """References only: {type, ref, sha256?, label?}. Anything else (e.g. message text) is dropped."""
    out = []
    for e in (evidence or [])[:50]:
        typ = str(e.get("type") or "")
        if typ not in EVIDENCE_TYPES:
            raise ValueError(f"evidence type must be one of {', '.join(EVIDENCE_TYPES)}")
        ref = str(e.get("ref") or "").strip()[:200]
        sha = str(e.get("sha256") or "").lower() or None
        label = str(e.get("label") or "").strip()[:200]
        if not ref and not sha:
            raise ValueError("evidence needs a ref (id) or a sha256")
        if sha and not HEX64.match(sha):
            raise ValueError("evidence sha256 must be 64 hex characters")
        out.append({"type": typ, "ref": ref, "sha256": sha, **({"label": label} if label else {})})
    return out


def clean_when(value: str) -> str:
    text = value.strip()
    try:
        day = date.fromisoformat(text) if len(text) == 10 else datetime.fromisoformat(text).date()
    except ValueError as exc:
        raise ValueError("when must be a date like 2026-11-30") from exc
    if day.year < 1900 or day > utcnow().date() + timedelta(days=1):
        raise ValueError("when cannot be in the future")
    return text[:32]


# ---- access -------------------------------------------------------------------------------------------------------
def can_view(db: Session, r: HHRecord, user_id: str) -> bool:
    """Its editors, everyone named in it, and whoever started it. Someone who left the group keeps what was sealed,
    not the group's open draft."""
    if can_edit(db, r, user_id) or (user_id == r.created_by and r.status == "sealed"):
        return True
    return db.execute(select(HHEntry.id).where(HHEntry.record_id == r.id, HHEntry.user_id == user_id)).first() is not None


def can_edit(db: Session, r: HHRecord, user_id: str) -> bool:
    """A group's record belongs to its current members; one without a group to whoever started it."""
    return is_member(db, r.group_id, user_id) if r.group_id else user_id == r.created_by


def can_delete(db: Session, r: HHRecord, user_id: str) -> bool:
    if r.status != "draft" or not can_edit(db, r, user_id):
        return False
    m = membership(db, r.group_id, user_id) if r.group_id else None
    return user_id == r.created_by or bool(m and m.role == "admin")


def lock(db: Session, record_id: str) -> HHRecord | None:
    """The row, locked until the request ends, so sealing and editing cannot interleave."""
    return db.execute(select(HHRecord).where(HHRecord.id == record_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def records_of(db: Session, user_id: str) -> list[HHRecord]:
    named = select(HHEntry.record_id).where(HHEntry.user_id == user_id)
    groups = [g.id for g in groups_of(db, user_id)]
    where = or_(HHRecord.created_by == user_id, HHRecord.id.in_(named), HHRecord.group_id.in_(groups))
    rows = db.execute(select(HHRecord).where(where).order_by(HHRecord.created_at.desc())).scalars()
    return [r for r in rows if can_view(db, r, user_id)]


def tell(db: Session, r: HHRecord, user_ids: set[str], actor_id: str, kind: str, title: str) -> None:
    for uid in sorted(user_ids - {actor_id}):
        if db.get(User, uid) is not None:
            notify(db, uid, f"humanhand.{kind}", title, r.title, {"record_id": r.id, "link": f"/human-hand/{r.id}"})


# ---- writing ------------------------------------------------------------------------------------------------------
def create(db: Session, user_id: str, item_id: str, title: str, group_id: str | None) -> HHRecord:
    if group_id and not is_member(db, group_id, user_id):
        raise PermissionError("you are not a member of that group")
    title = title.strip()[:300]
    if not title:
        raise ValueError("give the work a name")
    item_id = item_id.strip()[:64]
    if access.item_state(db, item_id, user_id)[0] == "hidden":
        raise ValueError("registered item not found, or you do not have access to it")
    r = HHRecord(item_id=item_id, title=title, group_id=group_id, created_by=user_id, version=1)
    db.add(r)
    db.flush()
    return r


def draft(r: HHRecord) -> None:
    if r.status != "draft":
        raise ValueError("record is sealed; start an amended version for changes")


def add_entry(db: Session, r: HHRecord, added_by: str, category: str, user_id: str, happened_at: str, summary: str,
              evidence: list[dict] | None) -> HHEntry:
    draft(r)
    if category not in CATEGORIES:
        raise ValueError(f"category must be one of {', '.join(CATEGORIES)}")
    if len(entries(db, r.id)) >= MAX_ENTRIES:
        raise ValueError(f"a record can hold {MAX_ENTRIES} contributions")
    u = db.get(User, user_id)
    if u is None or u.is_agent or u.status == "deleted" or not access.may_name(db, added_by, user_id, r.group_id):
        raise ValueError("name yourself, a member of the record's group or one of your connections (not an AI agent)")
    refs = [access.check_evidence(db, x, added_by) for x in clean_evidence(evidence)]
    e = HHEntry(record_id=r.id, category=category, user_id=user_id, happened_at=clean_when(happened_at),
                summary=summary.strip()[:2000], evidence=refs, added_by=added_by,
                confirmed_at=utcnow() if added_by == user_id else None)
    db.add(e)
    db.flush()
    tell(db, r, {user_id}, added_by, "named", "You were named in a Human Hand Record: confirm your part")
    return e


def _still_there(db: Session, e: HHEntry) -> HHRecord:
    """The record, locked, when it is still a draft and the entry was not removed in the meantime."""
    r = lock(db, e.record_id)
    row = db.execute(select(HHEntry.id).where(HHEntry.id == e.id)).first()
    if r is None or row is None:
        raise ValueError("this entry was removed; reload the page")
    draft(r)
    return r


def confirm(db: Session, e: HHEntry, user_id: str) -> HHEntry:
    if e.user_id != user_id:
        raise PermissionError("only the named contributor can confirm their entry")
    r = _still_there(db, e)
    if e.confirmed_at is None:
        e.confirmed_at, e.disputed_at, e.dispute_note = utcnow(), None, None
        db.flush()
        tell(db, r, {r.created_by, e.added_by}, user_id, "confirmed", "A contributor confirmed their part")
    return e


def dispute(db: Session, e: HHEntry, user_id: str, reason: str) -> HHEntry:
    if e.user_id != user_id:
        raise PermissionError("only the named contributor can dispute their entry")
    r = _still_there(db, e)
    e.confirmed_at, e.disputed_at, e.dispute_note = None, utcnow(), reason.strip()[:1000]
    db.flush()
    tell(db, r, {r.created_by, e.added_by}, user_id, "disputed", "A contributor disputes their part")
    return e


def remove_entry(db: Session, r: HHRecord, e: HHEntry, user_id: str) -> None:
    """The record's editors, the person named and whoever added it can take an unsealed entry out."""
    draft(r)
    if not (can_edit(db, r, user_id) or user_id in (e.user_id, e.added_by)):
        raise PermissionError("you cannot remove this entry")
    named = e.user_id
    db.delete(e)
    db.flush()
    if named == user_id:
        tell(db, r, {r.created_by}, user_id, "removed", "A contributor removed their entry")


def add_ai_use(db: Session, r: HHRecord, added_by: str | None, agent_or_model: str, tasks: list[str],
               source: str = "declared", detail: dict | None = None) -> HHAIUse:
    draft(r)
    if len(ai_uses(db, r.id)) >= MAX_AI_USES:
        raise ValueError(f"a record can hold {MAX_AI_USES} AI uses")
    a = HHAIUse(record_id=r.id, agent_or_model=agent_or_model.strip()[:200] or "unnamed AI tool",
                tasks=[str(t).strip()[:200] for t in tasks if str(t).strip()][:30], source=source,
                detail=detail or {}, added_by=added_by)
    db.add(a)
    db.flush()
    return a


def _audit_fn() -> Any:
    if not access.running("agents"):
        return None
    try:
        from agora.modules.agents import api as agents_api
    except ImportError:
        return None
    return getattr(agents_api, "audit_summary", None)


def can_import(db: Session, r: HHRecord, user_id: str) -> bool:
    return bool(r.status == "draft" and r.group_id and is_member(db, r.group_id, user_id) and _audit_fn())


def import_agent_audit(db: Session, r: HHRecord, actor_id: str) -> list[HHAIUse]:
    """Pull AI involvement (metadata only) from the agents log if agents.api offers `audit_summary`. Importing
    again replaces the earlier import."""
    draft(r)
    fn = _audit_fn()
    if not (fn and r.group_id and is_member(db, r.group_id, actor_id)):
        return []
    try:
        rows = fn(db, r.group_id) or []
    except FeatureUnavailable:
        return []
    for old in ai_uses(db, r.id):
        if old.source == "agents_audit":
            db.delete(old)
    out = []
    for row in rows:
        detail = {k: row.get(k) for k in ("agent_id", "count", "first_at", "last_at") if k in row}
        out.append(add_ai_use(db, r, actor_id, str(row.get("agent_name") or "AI agent"),
                              [str(a).replace("_", " ") for a in row.get("actions", [])], "agents_audit",
                              {k: v if isinstance(v, int | str) else str(v) for k, v in detail.items()}))
    return out


def delete_draft(db: Session, r: HHRecord, user_id: str) -> None:
    draft(r)
    if not can_delete(db, r, user_id):
        raise PermissionError("only the person who started the record or a group admin can delete it")
    for row in [*entries(db, r.id), *ai_uses(db, r.id)]:
        db.delete(row)
    db.delete(r)
    db.flush()


def amend(db: Session, r: HHRecord, user_id: str) -> HHRecord:
    """A new draft version of a sealed record. Other people have to confirm their part again."""
    if r.status != "sealed":
        raise ValueError("only a sealed record needs an amended version; edit the draft")
    open_one = db.execute(select(HHRecord).where(HHRecord.previous_id == r.id, HHRecord.status == "draft")).scalars().first()
    if open_one:
        return open_one
    if db.execute(select(HHRecord.id).where(HHRecord.previous_id == r.id)).first():
        raise ValueError("a newer version is already sealed; correct that one")
    item = r.item_id if access.item_state(db, r.item_id, user_id)[0] != "hidden" else ""
    new = HHRecord(item_id=item, title=r.title, group_id=r.group_id, created_by=user_id, previous_id=r.id,
                   version=(r.version or 1) + 1)
    db.add(new)
    db.flush()
    named = set()
    for e in entries(db, r.id):
        if db.get(User, e.user_id) is None:
            continue
        mine = e.user_id == user_id
        db.add(HHEntry(record_id=new.id, category=e.category, user_id=e.user_id, happened_at=e.happened_at,
                       summary=e.summary, evidence=e.evidence, added_by=user_id,
                       confirmed_at=utcnow() if mine else None))
        named.add(e.user_id)
    for a in ai_uses(db, r.id):
        db.add(HHAIUse(record_id=new.id, agent_or_model=a.agent_or_model, tasks=a.tasks, source=a.source,
                       detail=a.detail, added_by=a.added_by))
    db.flush()
    tell(db, new, named, user_id, "amending", "A record you are in is being amended: confirm your part again")
    return new


# ---- reading ------------------------------------------------------------------------------------------------------
def entries(db: Session, record_id: str) -> list[HHEntry]:
    return list(db.execute(select(HHEntry).where(HHEntry.record_id == record_id)
                           .order_by(HHEntry.happened_at, HHEntry.created_at, HHEntry.id)).scalars())


def ai_uses(db: Session, record_id: str) -> list[HHAIUse]:
    return list(db.execute(select(HHAIUse).where(HHAIUse.record_id == record_id)
                           .order_by(HHAIUse.created_at, HHAIUse.id)).scalars())


def sealed_names(r: HHRecord) -> dict[str, str]:
    """entry id -> the name as sealed."""
    o = r.openings or {}
    return {eid: (o.get("contributions") or {}).get(n, {}).get("name", "(deleted account)")
            if (o.get("contributions") or {}).get(n) else "(deleted account)"
            for eid, n in (o.get("entries") or {}).items()}


def _titled(db: Session, x: dict, viewer_id: str) -> dict:
    """A registered item is shown by its title, only to someone who can open it."""
    if x["type"] != "ipregistry" or x.get("private") or not x.get("ref"):
        return x
    found = access.item_state(db, x["ref"], viewer_id)[1]
    return {**x, "title": found["title"]} if found else x


def entry_dict(db: Session, e: HHEntry, viewer_id: str | None = None, names: dict[str, str] | None = None) -> dict:
    refs = e.evidence
    if viewer_id is not None:
        refs = [x if access.can_see_evidence(db, x["type"], x.get("ref") or "", viewer_id)
                else {"type": x["type"], "ref": "", "sha256": None, "private": True,
                      **({"label": x["label"]} if x.get("label") else {})} for x in refs]
        refs = [_titled(db, x, viewer_id) for x in refs]
    state = "confirmed" if e.confirmed_at else "disputed" if e.disputed_at else "waiting"
    return {"id": e.id, "category": e.category, "category_label": CATEGORIES[e.category], "user_id": e.user_id,
            "name": (names or {}).get(e.id) or access.name_of(db, e.user_id), "happened_at": e.happened_at,
            "summary": e.summary, "evidence": refs, "state": state, "confirmed": e.confirmed_at is not None,
            "confirmed_at": e.confirmed_at.isoformat() if e.confirmed_at else None,
            "dispute_note": e.dispute_note or "", "is_me": e.user_id == viewer_id,
            "added_by_me": e.added_by == viewer_id}


def _left_out(db: Session, r: HHRecord) -> int:
    """Contributions of removed accounts that are only in the version before this one."""
    if not r.previous_id:
        return 0
    return sum(db.get(User, e.user_id) is None for e in entries(db, r.previous_id))


def ai_dict(a: HHAIUse) -> dict:
    return {"id": a.id, "agent_or_model": a.agent_or_model, "tasks": a.tasks, "source": a.source, "detail": a.detail}


def blockers(es: list[dict]) -> list[str]:
    if not es:
        return ["Add at least one human contribution."]
    out = [f"{e['name']} has not confirmed their part yet." for e in es if e["state"] == "waiting"]
    out += [f"{e['name']} disputes an entry. Remove or replace it." for e in es if e["state"] == "disputed"]
    return list(dict.fromkeys(out))


def record_dict(db: Session, r: HHRecord, viewer_id: str | None = None) -> dict[str, Any]:
    sealed = r.status == "sealed"
    names = sealed_names(r) if sealed else None
    es = [entry_dict(db, e, viewer_id, names) for e in entries(db, r.id)]
    edit = viewer_id is None or can_edit(db, r, viewer_id)
    item_id, item, seal_id = r.item_id, None, r.seal_id
    if viewer_id is not None:
        item = access.item_state(db, r.item_id, viewer_id)[1]
        item = {"id": item["id"], "title": item["title"]} if item else None
        if not item and viewer_id != r.created_by:
            item_id = ""
        if seal_id and not access.seal_for(db, seal_id, viewer_id):
            seal_id = None
    newer = db.execute(select(HHRecord).where(HHRecord.previous_id == r.id)
                       .order_by(HHRecord.version.desc())).scalars().first()
    prev = db.get(HHRecord, r.previous_id) if r.previous_id else None
    in_group = bool(r.group_id and (viewer_id is None or is_member(db, r.group_id, viewer_id)))
    group = get_group(db, r.group_id).name if in_group and viewer_id and r.group_id else None
    return {
        "id": r.id, "item_id": item_id, "item": item, "title": r.title,
        "group_id": r.group_id if in_group else None, "group_name": group,
        "created_by": r.created_by, "created_by_name": access.name_of(db, r.created_by), "status": r.status,
        "seal_id": seal_id, "has_seal": bool(r.seal_id), "record_sha256": r.record_sha256,
        "sealed_at": r.sealed_at.isoformat() if r.sealed_at else None, "version": r.version or 1,
        "previous_id": prev.id if prev and (viewer_id is None or can_view(db, prev, viewer_id)) else None,
        "left_out": _left_out(db, r),
        "newer_id": newer.id if newer and (viewer_id is None or can_view(db, newer, viewer_id)) else None,
        "can_edit": edit, "is_creator": viewer_id == r.created_by,
        "can_delete": viewer_id is not None and can_delete(db, r, viewer_id), "blockers": [] if sealed else blockers(es),
        "can_import_ai": viewer_id is not None and can_import(db, r, viewer_id),
        "human_contributions": es, "ai_involvement": [ai_dict(a) for a in ai_uses(db, r.id)],
        "statement": STATEMENT,
    }
