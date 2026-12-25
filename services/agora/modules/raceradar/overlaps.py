"""Double-blind overlap between two groups: detection, what each side sees, and consent.

Neither side learns anything about the other unless both agree. That includes a "no": a side that did not decline sees
"waiting" until the window ends, whether the other group said no, deleted its draft or simply did not answer."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, User
from agora.modules.moderation import api as moderation

from . import keyed, people, scoring
from .models import RadarFingerprint, RadarOverlap, RadarRun
from .service import DISCLAIMER, aware

log = logging.getLogger("agora.raceradar")

CONSENT_WINDOW = timedelta(days=14)
MATURITY = timedelta(days=2)  # a draft is matched only after this long: submit-look-delete learns nothing
PAIR_QUIET = timedelta(days=90)  # the same two groups are not matched again for this long
MAX_PENDING = 3  # open matches per group


def _seal(db: Session, overlap: RadarOverlap, event: str, now: datetime) -> None:
    record = {"overlap_id": overlap.id, "event": event, "at": now.isoformat(),
              "fingerprints": sorted([overlap.fingerprint_a, overlap.fingerprint_b])}
    digest = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    try:
        from agora.modules.seal import api as seal

        s = seal.seal_hash(db, "raceradar", digest, "raceradar.overlap", meta={"event": event})
        overlap.seal_ids = [*(overlap.seal_ids or []), s.get("id")]
    except Exception:  # noqa: BLE001 - the record is a bonus: a sealing problem never blocks a match
        log.warning("could not seal a race radar audit record")


def run_overlap_check(db: Session, now: datetime | None = None) -> dict:
    """Daily job (v2): double-blind comparison between opted-in fingerprints of different groups."""
    now = now or utcnow()
    keyed.rekey_legacy(db)
    expired = 0
    for ov in db.execute(select(RadarOverlap).where(RadarOverlap.status == "pending")).scalars():
        if aware(ov.window_ends_at) <= now:
            ov.status = "expired"
            _seal(db, ov, "expired", now)
            expired += 1
    rows = db.execute(select(RadarFingerprint).where(RadarFingerprint.active.is_(True), RadarFingerprint.blind.is_(True),
                                                     RadarFingerprint.scheme == 2,
                                                     RadarFingerprint.key_name == (keyed.usable_key_name(db) or ""))
                      .order_by(RadarFingerprint.created_at, RadarFingerprint.id)).scalars()
    usable: dict[str, bool] = {}
    fps = [f for f in rows if aware(f.created_at) <= now - MATURITY
           and usable.setdefault(f.group_id, people.watching(db, f.group_id))]
    quiet: set[frozenset[str]] = set()
    pending: dict[str, int] = {}
    for ov in db.execute(select(RadarOverlap).where(or_(RadarOverlap.status == "pending",
                                                        RadarOverlap.detected_at > now - PAIR_QUIET))).scalars():
        quiet.add(frozenset((ov.group_a, ov.group_b)))
        if ov.status == "pending":
            for gid in (ov.group_a, ov.group_b):
                pending[gid] = pending.get(gid, 0) + 1
    found = 0
    for i, close in scoring.close_pairs([(set(f.keyword_hashes or []), set(f.phrase_hashes or [])) for f in fps]):
        a = fps[i]
        for b in (fps[j] for j in close):
            pair = frozenset((a.group_id, b.group_id))
            if (len(pair) < 2 or pair in quiet or pending.get(a.group_id, 0) >= MAX_PENDING
                    or pending.get(b.group_id, 0) >= MAX_PENDING):
                continue
            if not people.may_meet(db, a.group_id, b.group_id):
                quiet.add(pair)  # for this run
                continue
            ov = RadarOverlap(fingerprint_a=a.id, fingerprint_b=b.id, group_a=a.group_id, group_b=b.group_id,
                              detected_at=now, window_ends_at=now + CONSENT_WINDOW, status="pending")
            try:
                with db.begin_nested():
                    db.add(ov)
            except IntegrityError:  # found by a run happening at the same time
                continue
            quiet.add(pair)
            _seal(db, ov, "detected", now)
            # Both groups are told in the same transaction, with the same text.
            for gid in (a.group_id, b.group_id):
                pending[gid] = pending.get(gid, 0) + 1
                people.tell(db, gid, "raceradar.overlap", "Another group is working on something similar",
                            "Neither of you can see who the other is unless both groups agree.", "overlaps")
            found += 1
    db.add(RadarRun(kind="overlap", ran_at=now, checked=len(fps)))
    db.flush()
    return {"overlaps": found, "expired": expired}


def _side(ov: RadarOverlap, group_id: str) -> str:
    return "a" if ov.group_a == group_id else "b"


def view_status(db: Session, ov: RadarOverlap, group_id: str, now: datetime) -> str:
    """pending | revealed | declined (by us) | closed, as this side may see it."""
    side = _side(ov, group_id)
    other = ov.group_b if side == "a" else ov.group_a
    if (ov.consent_a if side == "a" else ov.consent_b) is False:
        return "declined"
    mine = db.get(RadarFingerprint, ov.fingerprint_a if side == "a" else ov.fingerprint_b)
    if ov.status == "revealed":
        return "revealed" if people.may_meet(db, group_id, other) else "closed"
    if mine is None or not mine.active or aware(ov.window_ends_at) <= now:
        return "closed"
    return "pending"


def overlap_out(db: Session, ov: RadarOverlap, group_id: str, viewer_id: str, now: datetime | None = None) -> dict:
    now = now or utcnow()
    side = _side(ov, group_id)
    status = view_status(db, ov, group_id, now)
    fp = db.get(RadarFingerprint, ov.fingerprint_a if side == "a" else ov.fingerprint_b)
    out = {"id": ov.id, "status": status, "detected_at": aware(ov.detected_at).isoformat(),
           "window_ends_at": aware(ov.window_ends_at).isoformat(), "created_at": aware(ov.detected_at).isoformat(),
           "your_fingerprint_id": fp.id if fp else None, "draft_label": keyed.open_label(fp.label) if fp else "",
           "label": (keyed.open_label(fp.label) if fp else "") or "A match with another group",
           "your_consent": ov.consent_a if side == "a" else ov.consent_b, "disclaimer": DISCLAIMER}
    if status == "revealed":
        other = ov.group_b if side == "a" else ov.group_a
        g = db.get(Group, other)
        if g is not None:
            contacts = [u for u in people.admins(db, other) if moderation.may_reach(db, viewer_id, u)]
            out["other_group"] = {"id": g.id, "name": g.name, "admins": [
                {"user_id": u, "display_name": db.get(User, u).display_name} for u in contacts]}
    return out


def overlaps(db: Session, group_id: str, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    people.require_member(db, group_id, user_id)
    rows = db.execute(select(RadarOverlap).where(or_(RadarOverlap.group_a == group_id, RadarOverlap.group_b == group_id))
                      .order_by(RadarOverlap.detected_at.desc(), RadarOverlap.id).limit(limit).offset(offset)).scalars()
    return [overlap_out(db, ov, group_id, user_id) for ov in rows]


def consent(db: Session, overlap_id: str, group_id: str, user_id: str, agree: bool, now: datetime | None = None) -> dict:
    now = now or utcnow()
    ov = db.execute(select(RadarOverlap).where(RadarOverlap.id == overlap_id).with_for_update()
                    .execution_options(populate_existing=True)).scalar_one_or_none()
    if ov is None or group_id not in (ov.group_a, ov.group_b):
        raise NotFound("match not found")
    people.require_member(db, group_id, user_id)
    people.require_admin(db, group_id, user_id)
    side = _side(ov, group_id)
    previous = ov.consent_a if side == "a" else ov.consent_b
    status = view_status(db, ov, group_id, now)
    if status == "pending" and previous is agree:
        return overlap_out(db, ov, group_id, user_id, now)
    if status != "pending":
        raise Conflict("this match is closed" if status != "revealed" else "both groups have already agreed")
    if side == "a":
        ov.consent_a, ov.consent_a_by = agree, user_id
    else:
        ov.consent_b, ov.consent_b_by = agree, user_id
    if ov.status == "pending":  # already closed by the other side: keep our answer, tell us nothing
        if not agree:
            ov.status = "declined"
            _seal(db, ov, "declined", now)
        elif ov.consent_a and ov.consent_b:
            other = ov.group_b if side == "a" else ov.group_a
            if people.may_meet(db, group_id, other):
                ov.status = "revealed"
                _seal(db, ov, "revealed", now)
                for gid in (ov.group_a, ov.group_b):
                    people.tell(db, gid, "raceradar.revealed", "Both groups agreed to meet",
                                "You can now see which group is working on something similar.", "overlaps")
            else:
                ov.status = "closed"
    db.flush()
    return overlap_out(db, ov, group_id, user_id, now)
