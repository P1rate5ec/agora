"""Who is named on an item: the index table, and names to show."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.models import User

from .models import IPPerson, IPRecord, IPTitle

GONE = "(deleted account)"


def _wanted(item: IPRecord | IPTitle) -> set[tuple[str, str]]:
    if isinstance(item, IPRecord):
        return {("contributor", c["user_id"]) for c in item.contributors or [] if c.get("user_id")}
    out = {("owner", o["user_id"]) for o in item.owners or [] if o.get("user_id")}
    out |= {("contributor", c) for c in (item.meta or {}).get("contributor_ids", []) if c}
    return out | {("creator", item.created_by)}


def sync(db: Session, item: IPRecord | IPTitle) -> None:
    db.flush()
    want = {(r, u) for r, u in _wanted(item) if u != GONE}
    rows = db.execute(select(IPPerson).where(IPPerson.item_id == item.id, IPPerson.role != "licensee")).scalars().all()
    have = {(r.role, r.user_id): r for r in rows}
    for key, row in have.items():
        if key not in want:
            db.delete(row)
    kind = "record" if isinstance(item, IPRecord) else "title"
    db.add_all(IPPerson(item_id=item.id, item_type=kind, user_id=u, role=r) for r, u in want - set(have))
    db.flush()


def items_of(db: Session, user_id: str, item_type: str, roles: Iterable[str] | None = None) -> list[str]:
    q = select(IPPerson.item_id).where(IPPerson.user_id == user_id, IPPerson.item_type == item_type)
    if roles:
        q = q.where(IPPerson.role.in_(list(roles)))
    return list(db.execute(q.distinct()).scalars())


def is_licensee(db: Session, item_id: str, user_id: str) -> bool:
    return db.scalar(select(IPPerson.id).where(IPPerson.item_id == item_id, IPPerson.user_id == user_id,
                                               IPPerson.role == "licensee")) is not None


def forget_item(db: Session, item_id: str) -> None:
    db.execute(delete(IPPerson).where(IPPerson.item_id == item_id))


def names(db: Session, ids: Iterable[str | None]) -> dict[str, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    rows = db.execute(select(User.id, User.display_name, User.status).where(User.id.in_(wanted))).all()
    known = {uid: ("Former member" if status == "deleted" else name or "Unnamed member") for uid, name, status in rows}
    return {i: known.get(i, "Former member") for i in wanted}


def check_humans(db: Session, ids: Iterable[str]) -> None:
    """The same answer for an unknown id, an AI agent and a closed account."""
    wanted = {i for i in ids if i}
    ok = set(db.execute(select(User.id).where(User.id.in_(wanted), User.is_agent.is_(False), User.status == "active")).scalars()) \
        if wanted else set()
    if wanted - ok:
        raise ValueError("someone you listed is not a member of Agora; add them by name instead")
