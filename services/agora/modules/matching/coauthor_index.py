"""Co-author index: `Fingerprint.coauthors` kept as rows of `matching_coauthor_keys` with an index on the key.

The network ranker's first version scanned every fingerprint's co-author list on each suggestions call. That is
fine for thousands of members and too slow for tens of thousands. This module answers the same question, "who
shares a co-author with me and who lists one of my own author keys", from two indexed queries.

The rows are written with every fingerprint (`sync`, called by `fingerprint.refresh`), whatever the switch says.
Reading from them is OFF unless `AGORA_MATCHING_COAUTHOR_INDEX=on`: fingerprints written before the table existed
have no rows until the migration's backfill (or `rebuild`) has run, and a half-filled index would silently drop
people from the network shelf. The answers are identical to the scan (tests/matching/test_network_extras.py;
blank keys are not indexed).
"""
from __future__ import annotations

import math
import os

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import recognition
from .models import CoauthorKey, Fingerprint

READ_ENV = "AGORA_MATCHING_COAUTHOR_INDEX"
CHUNK = 500  # keys per IN (...) list


def enabled() -> bool:
    return os.environ.get(READ_ENV, "off").strip().lower() in {"on", "1", "true", "yes"}


def sync(db: Session, user_id: str, keys: list[str] | None) -> None:
    """Make the member's index rows equal to `keys` (None or empty: no rows)."""
    from .fingerprint import _key

    want = {str(k)[:200] for k in keys or [] if str(k).strip()}
    have = set(db.execute(select(CoauthorKey.key).where(CoauthorKey.user_id == user_id)).scalars())
    gone = have - want
    if gone:
        db.execute(delete(CoauthorKey).where(CoauthorKey.user_id == user_id, CoauthorKey.key.in_(gone)))
    for key in sorted(want - have):
        db.add(CoauthorKey(user_id=user_id, key=key, norm=_key(key)[:200]))
    if gone or want - have:
        db.flush()


def rebuild(db: Session, batch: int = 500) -> int:
    """Rewrite the whole index from the fingerprints (after turning the switch on, or as a repair). Returns the
    number of members indexed."""
    n = 0
    last = ""
    hidden = recognition.opted_out_ids(db)  # never indexed again, whatever their fingerprint row says
    while True:
        rows = db.execute(select(Fingerprint.user_id, Fingerprint.coauthors).where(Fingerprint.user_id > last)
                          .order_by(Fingerprint.user_id).limit(batch)).all()
        if not rows:
            return n
        for user_id, coauthors in rows:
            sync(db, user_id, None if user_id in hidden else coauthors)
        n += len(rows)
        last = rows[-1][0]


def _chunks(items: list[str]) -> list[list[str]]:
    return [items[i:i + CHUNK] for i in range(0, len(items), CHUNK)]


def degrees(db: Session, keys: set[str]) -> dict[str, int]:
    """How many members list each of `keys` (keys nobody lists are left out)."""
    out: dict[str, int] = {}
    for part in _chunks(sorted(keys)):
        rows = db.execute(select(CoauthorKey.key, func.count()).where(CoauthorKey.key.in_(part))
                          .group_by(CoauthorKey.key))
        out.update({key: int(n) for key, n in rows})
    return out


def candidates(db: Session, viewer: Fingerprint, excluded: set[str],
               own: set[str] | None = None) -> tuple[dict[str, float], dict[str, int], set[str]]:
    """Same contract and same numbers as `network.network_candidates`, from the index."""
    mine = sorted({str(k)[:200] for k in viewer.coauthors or []})
    own = own or set()
    holders: dict[str, list[str]] = {}
    for part in _chunks(mine):
        rows = db.execute(select(CoauthorKey.key, CoauthorKey.user_id)
                          .where(CoauthorKey.key.in_(part), CoauthorKey.user_id != viewer.user_id))
        for key, user_id in rows:
            holders.setdefault(key, []).append(user_id)
    colleagues: set[str] = set()
    for part in _chunks(sorted(own)):
        colleagues |= set(db.execute(select(CoauthorKey.user_id).where(
            CoauthorKey.norm.in_(part), CoauthorKey.user_id != viewer.user_id)).scalars())
    degree = {key: len(ids) + 1 for key, ids in holders.items()}  # the viewer included, as in the scan
    scores: dict[str, float] = {}
    for key, ids in holders.items():
        weight = 1.0 / math.log(1.0 + degree[key])
        for user_id in ids:
            if user_id not in excluded:
                scores[user_id] = scores.get(user_id, 0.0) + weight
    return scores, degree, colleagues - excluded


def hub_mass(db: Session, user_ids: list[str]) -> dict[str, float]:
    """For each person: the total co-author weight they share with everybody (the sum, over their co-author keys,
    of the Adamic/Adar weight times the other members who list the key). A person with a large value shares
    someone with nearly everyone, so one more shared co-author says little about the pair (mutual.py)."""
    if not user_ids:
        return {}
    per_user: dict[str, list[str]] = {}
    for part in _chunks(sorted(set(user_ids))):
        for user_id, key in db.execute(select(CoauthorKey.user_id, CoauthorKey.key)
                                       .where(CoauthorKey.user_id.in_(part))):
            per_user.setdefault(user_id, []).append(key)
    deg = degrees(db, {k for keys in per_user.values() for k in keys})
    return {uid: sum((deg.get(k, 1) - 1) / math.log(1.0 + deg.get(k, 1)) for k in keys if deg.get(k, 1) > 1)
            for uid, keys in per_user.items()}
