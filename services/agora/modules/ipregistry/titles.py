"""Title layer: claims about who made and owns an item, co-signatures, objections, transfers.

A title records claims. `asserted` = not everyone listed on Agora has co-signed; `confirmed` = they have; `disputed` = a
listed person or a member of its group objects. Every change takes the title's row lock.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import Conflict
from agora.core.groups import is_member
from agora.core.notify import notify

from . import optional, people, versions
from .models import IPEvent, IPTitle
from .service import HEX64, own_vault_entry_ids

TITLE_STATEMENT = ("This page records claims and evidence made by members. It does not settle who owns anything. "
                   "It is not a patent, not an official copyright registration, and not legal advice, and it cannot "
                   "override the rights of a university, employer or funder.")
ITEM_KINDS = ("dataset", "model", "code", "analysis")
TOTAL_BPS = 10000
VISIBILITY = ("private", "group", "public")


def _event(db: Session, title_id: str, kind: str, actor_id: str | None, data: dict | None = None) -> IPEvent:
    ev = IPEvent(title_id=title_id, kind=kind, actor_id=actor_id, data=data or {})
    db.add(ev)
    db.flush()
    return ev


def lock(db: Session, t: IPTitle) -> IPTitle:
    """Row lock (Postgres) and a fresh read, so simultaneous co-signatures and changes are all kept."""
    db.flush()
    q = select(IPTitle).where(IPTitle.id == t.id).execution_options(populate_existing=True)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()
    return db.execute(q).scalar_one()


def normalize_owners(owners: list[dict]) -> list[dict]:
    out, seen = [], set()
    for o in owners or []:
        uid = o.get("user_id") or None
        name = str(o.get("name") or "").strip()[:200]
        if not uid and not name:
            raise ValueError("each owner needs a user_id or a name")
        bps = o.get("share_bps")
        if not isinstance(bps, int) or isinstance(bps, bool) or bps < 0:
            raise ValueError("share_bps must be a non-negative integer (basis points)")
        key = uid or f"name:{name}"
        if key in seen and name != people.GONE:
            raise ValueError("duplicate owner")
        seen.add(key)
        row = {"user_id": uid, "name": name, "share_bps": bps, "basis": str(o.get("basis") or "")[:300],
               "role": str(o.get("role") or "owner")[:32]}
        if o.get("never_confirmed"):
            row["never_confirmed"] = True
        out.append(row)
    if not out:
        raise ValueError("a title needs at least one owner")
    if sum(o["share_bps"] for o in out) != TOTAL_BPS:
        raise ValueError("owner shares must sum to exactly 10000 basis points")
    return out


def required_cosigners(t: IPTitle) -> set[str]:
    """Every listed human owner and every listed contributor with a user id must co-sign."""
    ids = {o["user_id"] for o in t.owners or [] if o.get("user_id")}
    ids |= {c for c in (t.meta or {}).get("contributor_ids", []) if c}
    return ids


def open_disputes(t: IPTitle) -> list[dict]:
    """[{"by": user id | None, "dispute_id": str | None}]; a title disputed before this list existed has one entry."""
    listed = (t.meta or {}).get("open_disputes")
    if listed is None and t.status == "disputed":
        return [{"by": None, "dispute_id": t.dispute_id}]
    return list(listed or [])


def recompute_status(t: IPTitle) -> None:
    if open_disputes(t):
        t.status = "disputed"
        return
    need = required_cosigners(t)
    # Someone who closed their account before answering never confirmed; their silence must not turn into a yes.
    silent = any(o.get("never_confirmed") for o in t.owners or [])
    t.status = "confirmed" if need and not silent and need <= set(t.cosigned_by or []) else "asserted"


def create_title(db: Session, created_by: str, item_kind: str, title: str, sha256_hex: str,
                 owners: list[dict] | None = None, group_id: str | None = None, meta: dict | None = None) -> IPTitle:
    meta = dict(meta or {})
    sha = (sha256_hex or "").lower()
    if item_kind not in ITEM_KINDS:
        raise ValueError(f"item_kind must be one of {', '.join(ITEM_KINDS)}")
    if not (title or "").strip():
        raise ValueError("title is required")
    if not HEX64.match(sha):
        raise ValueError("sha256 must be 64 hex characters")
    if group_id and not is_member(db, group_id, created_by):
        raise PermissionError("you are not a member of that group")
    meta["visibility"] = meta.get("visibility") or ("group" if group_id else "private")
    check_visibility(meta["visibility"], group_id)
    meta["vault_entry_ids"] = own_vault_entry_ids(db, created_by, meta.get("vault_entry_ids"))
    if owners is None and group_id:
        rulebook_info = _rulebook_owners(db, group_id, meta.get("ledger_subject_id"))
        if rulebook_info:
            owners = rulebook_info["owners"]
            meta["rulebook"] = {k: v for k, v in rulebook_info.items() if k not in ("owners", "statement")}
            meta["contributor_ids"] = [*(meta.get("contributor_ids") or []), *rulebook_info.get("contributor_ids", [])]
    if owners is None:
        owners = [{"user_id": created_by, "name": "", "share_bps": TOTAL_BPS, "basis": "creator's own claim"}]
    norm = normalize_owners(owners)
    meta["contributor_ids"] = sorted({str(c) for c in meta.get("contributor_ids") or [] if c})
    if meta["visibility"] == "public":
        optional.check_public_text(title, str(meta.get("ownership_basis") or ""))
    t = IPTitle(created_by=created_by, item_kind=item_kind, title=title.strip()[:300], sha256=sha, group_id=group_id,
                owners=norm, ownership_basis=str(meta.pop("ownership_basis", "") or "")[:2000],
                cosigned_by=[created_by] if created_by in {o["user_id"] for o in norm} else [], meta=meta)
    db.add(t)
    db.flush()
    t.seal_id = optional.seal_hash(db, created_by, sha, f"ip_title_{item_kind}", {"ipregistry_title_id": t.id, "title": t.title})
    versions.first(db, t, created_by)
    recompute_status(t)
    people.sync(db, t)
    _event(db, t.id, "created", created_by, {"owners": norm, "status": t.status, "seal_id": t.seal_id,
                                             "rulebook": meta.get("rulebook")})
    ask_cosign(db, t, set(), created_by)
    events.publish(db, "ipregistry.title_created", {"title_id": t.id, "created_by": created_by,
                                                    "group_id": group_id, "item_kind": item_kind})
    return t


def _rulebook_owners(db: Session, group_id: str, subject_id: str | None) -> dict | None:
    try:
        from agora.modules.rulebooks import api as rb_api

        return rb_api.default_owners(db, group_id, subject_id)
    except optional.OFF:
        return None


def check_visibility(visibility: str, group_id: str | None) -> None:
    if visibility not in VISIBILITY:
        raise ValueError("visibility must be private, group or public")
    if visibility == "group" and not group_id:
        raise ValueError("group visibility needs a group")


def ask_cosign(db: Session, t: IPTitle, already: set[str], actor_id: str | None) -> None:
    for uid in sorted(required_cosigners(t) - set(t.cosigned_by or []) - already - {actor_id}):
        notify(db, uid, "ipregistry.cosign_requested", "Someone listed you on a title",
               "Read what it says about you, then confirm it, object, or take your name off.", {"title_id": t.id})


def tell_parties(db: Session, t: IPTitle, kind: str, title: str, body: str, skip: str | None = None) -> None:
    for uid in sorted({t.created_by, *required_cosigners(t)} - {skip, people.GONE}):
        notify(db, uid, kind, title, body, {"title_id": t.id})


def visibility_of(t: IPTitle) -> str:
    return (t.meta or {}).get("visibility") or ("group" if t.group_id else "private")


def cosign(db: Session, t: IPTitle, user_id: str) -> IPTitle:
    t = lock(db, t)
    if user_id not in required_cosigners(t):
        raise PermissionError("only listed owners and contributors co-sign")
    if user_id not in (t.cosigned_by or []):
        t.cosigned_by = [*(t.cosigned_by or []), user_id]
        _event(db, t.id, "cosigned", user_id)
        was = t.status
        recompute_status(t)
        if t.status == "confirmed" and was != "confirmed":
            tell_parties(db, t, "ipregistry.title_confirmed", "Everyone listed confirmed a title", t.title, skip=user_id)
    db.flush()
    return t


def leave(db: Session, t: IPTitle, user_id: str) -> IPTitle:
    """ "That is not right, take my name off." A share goes back to whoever listed them
    (or to another member owner); nobody can be kept on a list."""
    t = lock(db, t)
    if user_id not in required_cosigners(t):
        raise PermissionError("you are not listed on this title")
    owners = [dict(o) for o in t.owners or []]
    mine = next((o for o in owners if o.get("user_id") == user_id), None)
    if mine is not None:
        owners.remove(mine)
        others = [o for o in owners if o.get("user_id")]
        heir = next((o for o in others if o["user_id"] == t.created_by), others[0] if others else None)
        if heir is None and (user_id == t.created_by or history(db, t.id, ("transfer",))):
            raise Conflict("you are the only owner; propose other owners, or delete the title")
        if heir is None:
            owners.append({"user_id": t.created_by, "name": "", "share_bps": mine["share_bps"], "basis": "share returned by a listed owner"})
        else:
            heir["share_bps"] += mine["share_bps"]
        t.owners = normalize_owners(owners)
    t.meta = {**(t.meta or {}), "contributor_ids": [c for c in (t.meta or {}).get("contributor_ids", []) if c != user_id]}
    t.cosigned_by = [u for u in t.cosigned_by or [] if u != user_id]
    recompute_status(t)
    people.sync(db, t)
    _event(db, t.id, "left_list", user_id)
    notify(db, t.created_by, "ipregistry.title_left", "Someone took their name off a title", t.title, {"title_id": t.id})
    return t


def new_version(db: Session, t: IPTitle, user_id: str, sha256_hex: str, note: str) -> IPTitle:
    """A new file. Co-signatures were about the old one, so everybody else is asked again."""
    t = lock(db, t)
    if t.status == "disputed":
        raise Conflict("this title is disputed; settle that first")
    v = versions.add(db, t, sha256_hex, note, user_id, f"ip_title_{t.item_kind}")
    t.cosigned_by = [user_id] if user_id in required_cosigners(t) else []
    recompute_status(t)
    _event(db, t.id, "version_added", user_id, {"version": v.version, "seal_id": v.seal_id})
    ask_cosign(db, t, set(), user_id)
    return t


def dispute(db: Session, t: IPTitle, user_id: str, statement: str) -> IPTitle:
    t = lock(db, t)
    before = open_disputes(t)
    if any(d["by"] == user_id for d in before):
        raise Conflict("you already object to this title")
    parties = sorted({t.created_by, user_id} | {o["user_id"] for o in t.owners or [] if o.get("user_id")} - {people.GONE})
    gid = t.group_id if t.group_id and all(is_member(db, t.group_id, p) for p in parties) else None
    dispute_id = optional.open_dispute(db, user_id, t.id, parties, statement, gid)
    t.meta = {**(t.meta or {}), "open_disputes": [*before, {"by": user_id, "dispute_id": dispute_id}]}
    t.dispute_id = dispute_id or t.dispute_id
    recompute_status(t)
    _event(db, t.id, "disputed", user_id, {"dispute_id": dispute_id, "statement": statement[:4000]})
    tell_parties(db, t, "ipregistry.title_disputed", "Someone objects to a title that lists you",
                 "It shows as disputed until this is settled.", skip=user_id)
    return t


def close_dispute(db: Session, t: IPTitle, by: str | None = None, dispute_id: str | None = None, outcome: str = "withdrawn") -> IPTitle:
    """The person who objected takes it back (`by`), or the dispute process ended with a result (`dispute_id`)."""
    t = lock(db, t)
    before = open_disputes(t)
    left = [d for d in before if not ((by and d["by"] == by) or (dispute_id and d["dispute_id"] == dispute_id))]
    if len(left) == len(before):
        raise Conflict("you have no open objection to this title")
    t.meta = {**(t.meta or {}), "open_disputes": left}
    t.dispute_id = left[-1]["dispute_id"] if left else None
    recompute_status(t)
    _event(db, t.id, "dispute_closed", by, {"outcome": outcome})
    tell_parties(db, t, "ipregistry.dispute_closed", "An objection to a title was closed", t.title, skip=by)
    return t


def objection(db: Session, t: IPTitle, user_id: str, statement: str) -> None:
    """Someone outside says a public title is wrong. The people on it are told and can answer; its status stays theirs,
    so a stranger cannot mark anyone's work as disputed."""
    if any(h["actor_id"] == user_id for h in history(db, t.id, ("objection",))):
        raise Conflict("you already sent an objection to this title")
    _event(db, t.id, "objection", user_id, {"statement": statement[:4000]})
    tell_parties(db, t, "ipregistry.title_objection", "Someone questions a public title that lists you",
                 "Open the title to read what they say.")


def record_transfer(db: Session, t: IPTitle, from_owner: str, to_owner: str, deal_id: str | None, terms_id: str | None,
                    share_bps: int | None = None) -> IPEvent:
    """Move `from_owner`'s share (all of it, or `share_bps`) to `to_owner`: when a deal completes, or when both said yes
    to a transfer. The terms travel with the item. Recording the same deal twice changes nothing."""
    from .licensing import active_terms
    from .models import IPTerms

    t = lock(db, t)
    done = next((e for e in db.execute(select(IPEvent).where(IPEvent.title_id == t.id, IPEvent.kind == "transfer")).scalars()
                 if deal_id and (e.data or {}).get("deal_id") == deal_id), None)
    if done:
        return done
    if t.status == "disputed":
        raise ValueError("this title is disputed; a transfer waits until that is settled")
    owners = [dict(o) for o in t.owners or []]
    src = next((o for o in owners if o.get("user_id") == from_owner), None)
    if src is None:
        raise ValueError("from_owner is not an owner of this title")
    if from_owner == to_owner:
        raise ValueError("this person already owns that share")
    if terms_id and (r := db.get(IPTerms, terms_id)) is not None and r.title_id != t.id:
        raise ValueError("terms belong to another title")
    moved = src["share_bps"] if share_bps is None else share_bps
    if share_bps is not None and (isinstance(share_bps, bool) or not isinstance(share_bps, int)):
        raise ValueError("share_bps must be a whole number of basis points")
    if not 0 < moved <= src["share_bps"] and (share_bps is not None or src["share_bps"]):
        raise ValueError("this is more than the share that can be transferred")
    whole = moved == src["share_bps"]
    basis = f"transfer via deal {deal_id}" if deal_id else "transfer agreed on Agora"
    dst = next((o for o in owners if o.get("user_id") == to_owner), None)
    if dst:
        dst["share_bps"] += moved
    if whole and dst:
        owners.remove(src)
    elif whole:
        src.update({"user_id": to_owner, "name": "", "basis": basis})
    else:
        src["share_bps"] -= moved
        if not dst:
            owners.append({"user_id": to_owner, "name": "", "share_bps": moved, "basis": basis})
    t.owners = normalize_owners(owners)
    signed = [u for u in t.cosigned_by or [] if u != from_owner or not whole]
    t.cosigned_by = [*signed, to_owner] if to_owner not in signed else signed
    active = active_terms(db, t.id)
    ev = _event(db, t.id, "transfer", from_owner, {"from_owner": from_owner, "to_owner": to_owner, "deal_id": deal_id,
                                                  "share_bps": moved, "terms_id": terms_id or (active.id if active else None)})
    recompute_status(t)
    people.sync(db, t)
    tell_parties(db, t, "ipregistry.title_transferred", "A share of a title changed hands", t.title)
    events.publish(db, "ipregistry.transferred", {"title_id": t.id, "from_owner": from_owner, "to_owner": to_owner,
                                                  "deal_id": deal_id})
    return ev


def history(db: Session, title_id: str, kinds: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    rows = db.execute(select(IPEvent).where(IPEvent.title_id == title_id).order_by(IPEvent.created_at)).scalars()
    return [{"id": e.id, "kind": e.kind, "actor_id": e.actor_id, "data": e.data, "at": e.created_at.isoformat()}
            for e in rows if not kinds or e.kind in kinds]


def is_party(t: IPTitle, user_id: str | None) -> bool:
    return user_id is not None and (t.created_by == user_id or user_id in required_cosigners(t))


def is_insider(db: Session, t: IPTitle, user_id: str | None) -> bool:
    """Sees the whole page: listed people, and the group it is shared with."""
    if user_id is None:
        return False
    return is_party(t, user_id) or bool(t.group_id and visibility_of(t) != "private" and is_member(db, t.group_id, user_id))


def can_view(db: Session, t: IPTitle, user_id: str | None) -> bool:
    if user_id is None:
        return False
    if is_insider(db, t, user_id):
        return True
    return visibility_of(t) == "public" and not optional.hidden_owner(db, t.created_by, user_id)


def member_owners(t: IPTitle) -> set[str]:
    return {o["user_id"] for o in t.owners or [] if o.get("user_id") and o.get("share_bps", 0) > 0}


def is_owner(t: IPTitle, user_id: str) -> bool:
    """A listed owner. Whoever made the page acts only while no member is listed as owner (a lab-owned item): after
    transferring their share they no longer decide anything."""
    owners = member_owners(t)
    return user_id in owners or (not owners and user_id == t.created_by)
