"""Names for the ledger: a deleted account is a former member, everyone else has their display name."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User

GONE = "Former member"


def names(db: Session, ids: Iterable[str]) -> dict[str, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    rows = db.execute(select(User.id, User.display_name, User.status).where(User.id.in_(wanted))).all()
    known = {uid: (GONE if status == "deleted" else name or "Unnamed member") for uid, name, status in rows}
    return {i: known.get(i, GONE) for i in wanted}
