"""Changes to a title that take more than one person's yes.

transfer: a member owner gives (part of) their share to someone; both must agree (adults only, checked in the route).
owners / terms / public: once other owners have co-signed, those owners must agree before the owners list or the terms
change or the page goes public. A proposal is made against the owners as they were; if they change first it is outdated.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import Text, cast, or_, select, update
from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound
from agora.core.notify import notify

from . import licensing, people, titlepage
from . import terms as T
from . import titles as TT
from .models import IPChange, IPEdge, IPTerms, IPTitle
from .service import disclosure_check

MAX_OPEN = 10


def _base(t: IPTitle) -> str:
    return hashlib.sha256(json.dumps([t.owners, (t.meta or {}).get("contributor_ids", [])], sort_keys=True).encode()).hexdigest()


def cosigned_owners(t: IPTitle) -> set[str]:
    return TT.member_owners(t) & set(t.cosigned_by or [])


def _prepare(db: Session, t: IPTitle, actor_id: str, kind: str, payload: dict) -> tuple[dict, set[str]]:
    """Validated payload and everybody whose yes is needed (the proposer included)."""
    if kind == "transfer":
        to, bps = str(payload.get("to_user_id") or ""), payload.get("share_bps")
        mine = next((o["share_bps"] for o in t.owners or [] if o.get("user_id") == actor_id), 0)
        if not to or to == actor_id:
            raise ValueError("choose who gets the share")
        people.check_humans(db, [to])
        if not isinstance(bps, int) or isinstance(bps, bool) or not 0 < bps <= mine:
            raise ValueError("you can only transfer a share you have")
        return {"from_user_id": actor_id, "to_user_id": to, "share_bps": bps, "note": str(payload.get("note") or "")[:1000]}, {actor_id, to}
    needed = {actor_id, *cosigned_owners(t)}
    if kind == "owners":
        owners = TT.normalize_owners(payload.get("owners") or [])
        contributors = sorted({str(c) for c in payload.get("contributor_ids") or [] if c})
        known = TT.required_cosigners(t)
        people.check_humans(db, ({o["user_id"] for o in owners if o["user_id"]} | set(contributors)) - known)
        return {"owners": owners, "contributor_ids": contributors}, needed
    if kind == "terms":
        clean = {k: payload.get(k) for k in ("licence_key", "field_of_use", "expires_on", "custom_text", "declared")}
        props = T.properties_for(str(clean["licence_key"] or ""), clean["field_of_use"], clean["expires_on"], clean["declared"])
        if props["licence_key"] == "custom" and not (clean["custom_text"] or "").strip():
            raise ValueError("custom licence needs custom_text")
        return clean, needed
    return {}, needed  # public


def propose(db: Session, t: IPTitle, actor_id: str, kind: str, payload: dict) -> IPChange:
    """Applied at once when nobody else's yes is needed."""
    t = TT.lock(db, t)
    if t.status == "disputed" and kind != "terms":
        raise Conflict("this title is disputed; settle that first")
    payload, needed = _prepare(db, t, actor_id, kind, payload)
    open_ = [c for c in changes_of(db, t.id) if c.status == "open"]
    if len(open_) >= MAX_OPEN or any(c.kind == kind for c in open_ if kind != "transfer"):
        raise Conflict("a change like this is already waiting for an answer")
    c = IPChange(title_id=t.id, kind=kind, proposed_by=actor_id, payload=payload, needed=sorted(needed), agreed=[actor_id],
                 base=_base(t))
    db.add(c)
    db.flush()
    if needed == {actor_id}:
        _apply(db, t, c)
    else:
        for uid in needed - {actor_id}:
            notify(db, uid, "ipregistry.change_proposed", "A title change needs your answer", t.title, {"title_id": t.id})
    return c


def _load(db: Session, change_id: str, user_id: str) -> tuple[IPChange, IPTitle]:
    c = db.get(IPChange, change_id)
    if c is None or user_id not in c.needed:
        raise NotFound("change not found")
    t = TT.lock(db, db.get(IPTitle, c.title_id))  # type: ignore[arg-type]
    db.refresh(c)
    if c.status != "open":
        raise Conflict("this change is no longer open")
    return c, t


def agree(db: Session, change_id: str, user_id: str, acknowledged: bool | None = None) -> IPChange:
    c, t = _load(db, change_id, user_id)
    if c.base != _base(t) or (t.status == "disputed" and c.kind != "terms"):
        c.status = "outdated"
        db.flush()
        return c
    if c.kind == "public":
        disclosure_check("public", acknowledged)
    if user_id not in c.agreed:
        c.agreed = [*c.agreed, user_id]
    if set(c.agreed) >= set(c.needed):
        _apply(db, t, c)
    db.flush()
    return c


def refuse(db: Session, change_id: str, user_id: str) -> IPChange:
    c, t = _load(db, change_id, user_id)
    c.status = "withdrawn" if user_id == c.proposed_by else "declined"
    db.flush()
    for uid in set(c.needed) - {user_id}:
        notify(db, uid, "ipregistry.change_closed", "A title change was not agreed", t.title, {"title_id": t.id})
    return c


def _apply(db: Session, t: IPTitle, c: IPChange) -> None:
    p = c.payload
    if c.kind == "transfer":
        TT.record_transfer(db, t, p["from_user_id"], p["to_user_id"], None, None, p["share_bps"])
    elif c.kind == "owners":
        already = TT.required_cosigners(t)
        t.owners = TT.normalize_owners(p["owners"])
        t.meta = {**{k: v for k, v in (t.meta or {}).items() if k != "rulebook"}, "contributor_ids": p["contributor_ids"]}
        t.cosigned_by = sorted(set(c.agreed) & TT.required_cosigners(t))
        TT.recompute_status(t)
        people.sync(db, t)
        TT._event(db, t.id, "owners_changed", c.proposed_by, {"owners": t.owners})
        TT.ask_cosign(db, t, set(), c.proposed_by)
        for uid in already - TT.required_cosigners(t) - {c.proposed_by}:
            notify(db, uid, "ipregistry.title_removed", "You are no longer listed on a title", t.title, {"title_id": t.id})
    elif c.kind == "terms":
        licensing.attach_terms(db, t, c.proposed_by, p["licence_key"], p["field_of_use"], p["expires_on"], p["custom_text"], p["declared"])
    else:
        titlepage.edit(db, t, None, "public", None, True, c.proposed_by)
    c.status = "done"
    db.flush()


def changes_of(db: Session, title_id: str) -> list[IPChange]:
    return list(db.execute(select(IPChange).where(IPChange.title_id == title_id).order_by(IPChange.created_at.desc())).scalars())


def forget_user(db: Session, user_id: str) -> None:
    """An open change that waits for (or was made by) someone who left can never complete."""
    for c in db.execute(select(IPChange).where(IPChange.status == "open")).scalars():
        if user_id in c.needed:
            c.status = "outdated"
    for c in db.execute(select(IPChange).where(or_(IPChange.proposed_by == user_id, *(
            cast(col, Text).contains(user_id, autoescape=True) for col in (IPChange.needed, IPChange.agreed, IPChange.payload))))).scalars():
        payload = dict(c.payload or {})
        if c.proposed_by == user_id:
            payload.pop("note", None)
            c.proposed_by = people.GONE
        if payload.get("owners"):
            payload["owners"] = [{**o, "user_id": None, "name": people.GONE} if o.get("user_id") == user_id else o
                                 for o in payload["owners"]]
        c.payload = {k: [x for x in v if x != user_id] if isinstance(v, list) else people.GONE if v == user_id else v
                     for k, v in payload.items()}
        c.needed, c.agreed = [u for u in c.needed if u != user_id], [u for u in c.agreed if u != user_id]
    for model, col in ((IPEdge, IPEdge.added_by), (IPTerms, IPTerms.attached_by), (IPTitle, IPTitle.created_by)):
        db.execute(update(model).where(col == user_id).values({col: people.GONE}))


def to_dict(db: Session, c: IPChange, viewer_id: str) -> dict[str, Any]:
    ids = {*c.needed, c.proposed_by, *[o.get("user_id") for o in (c.payload or {}).get("owners", [])],
           *(c.payload or {}).get("contributor_ids", [])}
    return {"id": c.id, "title_id": c.title_id, "kind": c.kind, "proposed_by": c.proposed_by, "payload": c.payload,
            "needed": c.needed, "agreed": c.agreed, "status": c.status, "created_at": c.created_at.isoformat(),
            "my_answer_needed": c.status == "open" and viewer_id in c.needed and viewer_id not in c.agreed,
            "people": people.names(db, ids)}
