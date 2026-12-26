"""Export and deletion of a member's data."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User

from . import service
from .models import HHAIUse, HHEntry, HHRecord

GONE = "(deleted account)"


def export_user_data(db: Session, user_id: str) -> dict:
    own = db.execute(select(HHRecord).where(HHRecord.created_by == user_id)).scalars()
    mine = db.execute(select(HHEntry).where(HHEntry.user_id == user_id)).scalars()
    ai = db.execute(select(HHAIUse).where(HHAIUse.added_by == user_id)).scalars()
    return {"statement": service.STATEMENT, "records": [service.record_dict(db, r, user_id) for r in own],
            "my_entries": [{**service.entry_dict(db, e, user_id), "record_id": e.record_id} for e in mine],
            "ai_uses_i_added": [{**service.ai_dict(a), "record_id": a.record_id} for a in ai]}


def _forget_openings(db: Session, r: HHRecord, user_id: str) -> None:
    """Remove the person's name, notes and links beside the sealed text. The text itself does not change."""
    o = r.openings
    if not o:
        return
    theirs = {n for n, uid in (o.get("people") or {}).items() if uid == user_id}
    o = {**o, "contributions": {n: v for n, v in (o.get("contributions") or {}).items() if n not in theirs},
         "people": {n: (GONE if n in theirs else uid) for n, uid in (o.get("people") or {}).items()}}
    if r.created_by == user_id:
        o["work"] = None
    r.openings = o


def delete_user_data(db: Session, user_id: str) -> None:
    """Drafts only the person is in are deleted; drafts with other people's entries stay with them. Sealed records
    are evidence others rely on: the person's name, notes and references are erased and the entry stays anonymous."""
    for r in db.execute(select(HHRecord).where(HHRecord.created_by == user_id, HHRecord.status == "draft")).scalars():
        es = service.entries(db, r.id)
        others = [e for e in es if e.user_id != user_id and db.get(User, e.user_id) is not None]
        if not others:
            for row in [*es, *service.ai_uses(db, r.id)]:
                db.delete(row)
            db.delete(r)
            continue
        r.item_id = ""
        if not r.group_id:  # no group to carry it on: it passes to a contributor so their entry is not stranded
            r.created_by = others[0].user_id
            service.tell(db, r, {r.created_by}, user_id, "handed_over", "A draft record you are in is now yours")
    db.flush()
    sealed_ids = select(HHEntry.record_id).where(HHEntry.user_id == user_id)
    for r in db.execute(select(HHRecord).where(HHRecord.status == "sealed", (HHRecord.created_by == user_id)
                                               | HHRecord.id.in_(sealed_ids))).scalars():
        _forget_openings(db, r, user_id)
        if r.created_by == user_id:
            r.item_id = ""
    for e in db.execute(select(HHEntry).where(HHEntry.user_id == user_id)).scalars():
        r = db.get(HHRecord, e.record_id)
        if r is not None and r.status == "draft":
            db.delete(e)
        else:
            e.user_id, e.summary, e.evidence, e.dispute_note = GONE, "", [], None
    db.flush()
    for e in db.execute(select(HHEntry).where(HHEntry.added_by == user_id)).scalars():
        e.added_by = GONE
    for a in db.execute(select(HHAIUse).where(HHAIUse.added_by == user_id)).scalars():
        a.added_by = None
    for r in db.execute(select(HHRecord).where(HHRecord.created_by == user_id)).scalars():
        r.created_by = GONE
    db.flush()
