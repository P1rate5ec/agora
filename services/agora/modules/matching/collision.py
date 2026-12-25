"""Collision of the Week: an opt-in weekly intro to someone in a distant field whose work quietly overlaps."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import deps, ranking, textsim
from .fingerprint import current as current_fingerprint
from .fingerprint import get_fingerprint
from .models import Collision, CollisionOptIn, Fingerprint
from .service import _active_humans, shown_name, skipped_ids

MIN_SIMILARITY = 0.08  # "quietly overlaps": some textual overlap is required
NEIGHBOURS = 25


def week_of(now: datetime) -> str:
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def pair_key(a: str, b: str) -> str:
    return ":".join(sorted((a, b)))


def set_opt_in(db: Session, user_id: str, opted_in: bool) -> dict:
    row = db.execute(select(CollisionOptIn).where(CollisionOptIn.user_id == user_id)).scalar_one_or_none()
    if row is None:
        row = CollisionOptIn(user_id=user_id)
        db.add(row)
    row.opted_in = opted_in
    db.flush()
    return {"opted_in": opted_in}


def is_opted_in(db: Session, user_id: str) -> bool:
    row = db.execute(select(CollisionOptIn).where(CollisionOptIn.user_id == user_id)).scalar_one_or_none()
    return bool(row and row.opted_in)


def current_row(db: Session, user_id: str, now: datetime | None = None) -> Collision | None:
    """The member's Collision of THIS ISO week (the latest, should there be more), or None. The card shows it and
    `/suggestions` leaves its partner out; older Collisions are neither shown nor excluded (review 2 finding 5)."""
    return db.execute(
        select(Collision)
        .where(or_(Collision.user_a == user_id, Collision.user_b == user_id),
               Collision.week == week_of(now or utcnow()))
        .order_by(Collision.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def current_partner(db: Session, user_id: str, now: datetime | None = None) -> str | None:
    row = current_row(db, user_id, now)
    return None if row is None else (row.user_b if row.user_a == user_id else row.user_a)


def current(db: Session, user_id: str, now: datetime | None = None) -> dict:
    row = current_row(db, user_id, now)
    out: dict = {"opted_in": is_opted_in(db, user_id), "collision": None}
    if row is None:
        return out
    other_id = row.user_b if row.user_a == user_id else row.user_a
    users = _active_humans(db, [other_id])  # reachable people only (moderation.api.reachable_ids)
    if other_id not in users or deps.is_blocked(db, user_id, other_id) or other_id in skipped_ids(db, user_id):
        return out  # skipped, blocked either way, or unreachable: no card, as in the suggestions
    fm, fo = get_fingerprint(db, user_id), get_fingerprint(db, other_id)
    if fm is None or fo is None:
        return out
    visible = deps.visible_profile(db, other_id, user_id)
    bridge = bridge_line(fm, fo, ranking.features(fm, fo), visible)
    out["collision"] = {
        "week": row.week,
        "user_id": other_id,
        "display_name": shown_name(visible),  # audit B9
        "bridge": bridge,
        "score": ranking.display_score(row.score),
    }
    return out


def bridge_line(a: Fingerprint, b: Fingerprint, feats: dict, visible: dict | None) -> str:
    """Explain the bridge from data only (shared methods/topics/keywords across the two fields), as seen by a.
    `visible` is b's profile as a may see it; None names nothing of b's (fail closed, audit N4)."""
    t = ranking.visible_terms(visible)
    shown = ranking.shown_features(feats, visible)
    methods, topics = shown["methods"], shown["topics"]
    b_fields = [f for f in (b.fields or []) if f in t["fields"]]
    fa = a.fields[0] if a.fields else "your field"
    fb = b_fields[0] if b_fields else "another field"
    if methods:
        what = f"you both use {ranking._list(methods)}"
    elif topics:
        what = f"you both work on {ranking._list(topics)}"
    else:
        kw = ranking.shared_words(a, b, t)
        what = f"your work shares the ideas {ranking._list(kw, 3)}" if kw else "your research descriptions overlap"
    return f"{fa.capitalize()} meets {fb}: {what}."


def _distant(feats: dict) -> bool:
    return feats["cross"] >= 0.99


def run_weekly_collisions(db: Session, now: datetime) -> list[Collision]:
    """Pick this week's pairs among opted-in people. Each person gets at most one; a pair never repeats."""
    week = week_of(now)
    opted = set(db.execute(select(CollisionOptIn.user_id).where(CollisionOptIn.opted_in.is_(True))).scalars())
    already = db.execute(select(Collision.user_a, Collision.user_b).where(Collision.week == week)).all()
    busy = {u for pair in already for u in pair}
    eligible = set(_active_humans(db, sorted(opted - busy)))
    used_pairs = set(db.execute(select(Collision.pair_key)).scalars())

    candidates: list[tuple[float, str, str, dict]] = []
    skipped: dict[str, set[str]] = {}
    prints = {uid: current_fingerprint(db, uid) for uid in sorted(eligible)}  # all rebuilt before any is compared
    for uid, fp in prints.items():
        if fp is None or not fp.vector:
            continue
        others = eligible - {uid}
        if not others:
            continue
        for other, sim in textsim.nearest(
            db, fp.vector, k=NEIGHBOURS, version=fp.index_version,
            where=[Fingerprint.user_id.in_(sorted(others))],
        ):
            if uid > other.user_id or ranking.calibrate(sim, ranking.sim_floor()) < MIN_SIMILARITY:
                continue  # each unordered pair once
            feats = ranking.features(fp, other, sim)
            if not _distant(feats) or pair_key(uid, other.user_id) in used_pairs:
                continue
            if (not ranking.pair_allowed(fp, other) or deps.is_blocked(db, uid, other.user_id)
                    or not deps.teen_pair_allowed(db, uid, other.user_id)):
                continue
            if deps.are_connected(db, uid, other.user_id) or deps.has_pending(db, uid, other.user_id):
                continue
            if other.user_id in skipped.setdefault(uid, skipped_ids(db, uid)) or uid in skipped.setdefault(
                    other.user_id, skipped_ids(db, other.user_id)):
                continue  # either skipped the other
            s = feats["sim"] + 0.3 * feats["methods"] + 0.1 * feats["topics"]
            candidates.append((s, uid, other.user_id, feats))

    candidates.sort(key=lambda t: (-t[0], t[1], t[2]))
    created: list[Collision] = []
    taken: set[str] = set()
    for s, a, b, feats in candidates:
        if a in taken or b in taken:
            continue
        fa, fb = get_fingerprint(db, a), get_fingerprint(db, b)
        assert fa is not None and fb is not None
        row = Collision(pair_key=pair_key(a, b), user_a=a, user_b=b, week=week, score=s,
                        bridge=bridge_line(fa, fb, feats, deps.visible_profile(db, b, a)), created_at=now)
        db.add(row)
        taken |= {a, b}
        created.append(row)
    db.flush()
    for row in created:
        for me, other in ((row.user_a, row.user_b), (row.user_b, row.user_a)):
            fm, fo = get_fingerprint(db, me), get_fingerprint(db, other)
            if fm is None or fo is None:
                continue
            visible = deps.visible_profile(db, other, me)
            line = bridge_line(fm, fo, ranking.features(fm, fo), visible)
            notify(db, me, "matching.collision", f"Collision of the Week: {shown_name(visible)}", line,
                   {"user_id": other, "week": row.week})
        events.publish(db, "matching.collision_created", {"user_a": row.user_a, "user_b": row.user_b, "week": week})
    return created
