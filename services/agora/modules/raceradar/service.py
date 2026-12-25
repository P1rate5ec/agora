"""A group's fingerprints and its preprint alerts. Overlaps between groups: overlaps.py; the daily jobs: watch.py."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.crypto import seal_secret
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember
from agora.modules.moderation import api as moderation

from . import keyed, people
from .models import RadarAlert, RadarFingerprint, RadarOverlap

MIN_WORDS = 25
MIN_BLIND_WORDS = 40
MIN_BLIND_PAIRS = 25
MAX_WORDS = 600
MAX_PAIRS = 900
SUBMISSIONS_PER_DAY = 5  # per group
USER_SUBMISSIONS_PER_DAY = 10
BLIND_PER_30_DAYS = 6  # per group, deleted ones included: deleting does not buy more guesses
MAX_ACTIVE = 10
MAX_ACTIVE_BLIND = 3
COOLDOWN = timedelta(days=7)  # no new blind fingerprints for a group after an overlap involved it
HEX64 = re.compile(r"^[0-9a-f]{64}$")
CATEGORY = re.compile(r"^(?:astro-ph|cond-mat|cs|econ|eess|gr-qc|hep-ex|hep-lat|hep-ph|hep-th|math|math-ph|nlin|"
                      r"nucl-ex|nucl-th|physics|q-bio|q-fin|quant-ph|stat)(?:\.[A-Za-z-]{2,12})?$")
DISCLAIMER = ("No alert does not mean nobody is working on this: Race Radar only sees groups and preprints it "
              "knows about, and only when they are close enough.")


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def fingerprint_out(fp: RadarFingerprint, usable_key: str | None) -> dict:
    return {"id": fp.id, "group_id": fp.group_id, "label": keyed.open_label(fp.label), "categories": fp.categories,
            "blind": fp.blind, "active": fp.active,
            "needs_adding_again": fp.active and fp.scheme == 2 and fp.key_name != usable_key, "keyword_count": len(fp.keyword_hashes or []),
            "created_at": aware(fp.created_at).isoformat() if fp.created_at else None}


def _checked_hashes(values: list[str], limit: int) -> list[str]:
    out = sorted({v.lower() for v in values})
    if len(out) > limit or not all(HEX64.match(h) for h in out):
        raise BadRequest("the fingerprint is not valid: send it again from this app")
    return out


def _lock_group(db: Session, group_id: str) -> None:
    db.execute(select(Group.id).where(Group.id == group_id).with_for_update())


def _count(db: Session, *where) -> int:
    return db.execute(select(func.count()).select_from(RadarFingerprint).where(*where)).scalar_one()


def register(db: Session, group_id: str, user_id: str, words: list[str], pairs: list[str], categories: list[str],
             label: str = "", blind: bool = False, now: datetime | None = None) -> dict:
    people.require_admin(db, group_id, user_id)
    now = now or utcnow()
    words, pairs = _checked_hashes(words, MAX_WORDS), _checked_hashes(pairs, MAX_PAIRS)
    if len(words) < MIN_WORDS:
        raise BadRequest(f"the draft is too short: write at least {MIN_WORDS} different words about it")
    if blind and (len(words) < MIN_BLIND_WORDS or len(pairs) < MIN_BLIND_PAIRS):
        raise BadRequest(f"to be matched with other groups, describe the work in full sentences with at least "
                         f"{MIN_BLIND_WORDS} different words (an abstract is ideal)")
    cats = list(dict.fromkeys(c.strip() for c in categories if c.strip()))
    if len(cats) > 5 or not all(CATEGORY.match(c) for c in cats):
        raise BadRequest("choose up to 5 arXiv subject areas, such as cs.LG or q-bio.NC")
    if not cats and not blind:
        raise BadRequest("choose at least one subject area to watch, or turn on matching with other groups")
    _lock_group(db, group_id)  # the caps below must hold when two admins submit at once
    mine = RadarFingerprint.group_id == group_id
    if _count(db, mine, RadarFingerprint.created_at >= now - timedelta(days=1)) >= SUBMISSIONS_PER_DAY:
        raise HTTPException(429, f"a group can add at most {SUBMISSIONS_PER_DAY} drafts a day")
    if _count(db, mine, RadarFingerprint.active.is_(True)) >= MAX_ACTIVE:
        raise Conflict(f"a group can watch at most {MAX_ACTIVE} drafts: delete one first")
    if blind:
        _check_blind_limits(db, group_id, user_id, now)
    if not moderation.allow_action(db, user_id, "raceradar.fingerprint", USER_SUBMISSIONS_PER_DAY, 86400):
        raise HTTPException(429, "you have added too many drafts today")
    name, key = keyed.tag_key(db)
    fp = RadarFingerprint(group_id=group_id, created_by=user_id, label=seal_secret(label.strip()[:80]), vector=None,
                          keyword_hashes=keyed.tags(key, words), phrase_hashes=keyed.tags(key, pairs), scheme=2,
                          key_name=name, categories=cats, blind=blind, active=True)
    fp.created_at = now
    db.add(fp)
    db.flush()
    return fingerprint_out(fp, name)


def _check_blind_limits(db: Session, group_id: str, user_id: str, now: datetime) -> None:
    mine = RadarFingerprint.group_id == group_id
    # drafts whose tags can no longer be read guess nothing: adding them again is not a new try
    usable = keyed.usable_key_name(db) or ""
    blind = RadarFingerprint.blind.is_(True) & (RadarFingerprint.key_name == usable)
    if _count(db, mine, blind, RadarFingerprint.active.is_(True)) >= MAX_ACTIVE_BLIND:
        raise Conflict(f"a group can match at most {MAX_ACTIVE_BLIND} drafts with other groups at a time")
    if _count(db, mine, blind, RadarFingerprint.created_at >= now - timedelta(days=30)) >= BLIND_PER_30_DAYS:
        raise HTTPException(429, f"a group can start at most {BLIND_PER_30_DAYS} matched drafts in 30 days")
    admin_of = select(GroupMember.group_id).where(GroupMember.user_id == user_id, GroupMember.role == "admin",
                                                   GroupMember.left_at.is_(None))
    if _count(db, RadarFingerprint.group_id.in_(admin_of), blind, RadarFingerprint.active.is_(True)) >= 6:
        raise Conflict("your groups already match as many drafts with other groups as one person may run")
    last = db.execute(select(func.max(RadarOverlap.detected_at)).where(
        or_(RadarOverlap.group_a == group_id, RadarOverlap.group_b == group_id))).scalar_one()
    if last is not None and aware(last) > now - COOLDOWN:
        raise HTTPException(429, "after a match, a group waits 7 days before matching a new draft")


def list_fingerprints(db: Session, group_id: str, user_id: str) -> list[dict]:
    people.require_member(db, group_id, user_id)
    keyed.rekey_legacy(db)
    rows = db.execute(select(RadarFingerprint).where(
        RadarFingerprint.group_id == group_id, RadarFingerprint.active.is_(True))
        .order_by(RadarFingerprint.created_at.desc())).scalars()
    usable = keyed.usable_key_name(db)
    return [fingerprint_out(f, usable) for f in rows]


def delete_fingerprint(db: Session, fingerprint_id: str, user_id: str) -> dict:
    """Forget a draft: its tags, label and alerts go. The empty row stays so that the daily limits still count it."""
    fp = db.get(RadarFingerprint, fingerprint_id)
    if fp is None or core_groups.membership(db, fp.group_id, user_id) is None or not fp.active:
        raise NotFound("draft not found")
    people.require_admin(db, fp.group_id, user_id)
    forget(db, fp)
    db.flush()
    return fingerprint_out(fp, None)


def forget(db: Session, fp: RadarFingerprint) -> None:
    fp.active, fp.vector, fp.keyword_hashes, fp.phrase_hashes, fp.label, fp.categories = False, None, [], [], "", []
    for a in db.execute(select(RadarAlert).where(RadarAlert.fingerprint_id == fp.id)).scalars():
        db.delete(a)
    for ov in db.execute(select(RadarOverlap).where(RadarOverlap.status == "pending", or_(
            RadarOverlap.fingerprint_a == fp.id, RadarOverlap.fingerprint_b == fp.id))).scalars():
        ov.status = "closed"


def alerts(db: Session, group_id: str, user_id: str, dismissed: bool = False, limit: int = 20,
           offset: int = 0) -> dict:
    people.require_member(db, group_id, user_id)
    keyed.rekey_legacy(db)
    where = (RadarAlert.group_id == group_id,
             RadarAlert.dismissed_at.is_not(None) if dismissed else RadarAlert.dismissed_at.is_(None))
    total = db.execute(select(func.count()).select_from(RadarAlert).where(*where)).scalar_one()
    rows = list(db.execute(select(RadarAlert).where(*where).order_by(RadarAlert.created_at.desc(), RadarAlert.id)
                           .limit(limit).offset(offset)).scalars())
    labels = {f.id: keyed.open_label(f.label) for f in db.execute(select(RadarFingerprint).where(
        RadarFingerprint.id.in_([a.fingerprint_id for a in rows]))).scalars()}
    return {"disclaimer": DISCLAIMER, "total": total,
            "alerts": [alert_out(a, labels.get(a.fingerprint_id, "")) for a in rows]}


def alert_out(a: RadarAlert, draft_label: str) -> dict:
    paper = keyed.open_paper(a.paper)
    unreadable = keyed.is_unreadable(a.paper)
    url = str(paper.get("url") or "")
    paper["url"] = url if url.startswith(("https://", "http://")) else None
    return {"id": a.id, "fingerprint_id": a.fingerprint_id, "draft_label": draft_label, "paper": paper,
            "label": "An alert that can no longer be read" if unreadable
            else str(paper.get("title") or paper.get("doi") or "Possible overlap"), "unreadable": unreadable,
            "why": keyed.open_json(a.why, []), "dismissed": a.dismissed_at is not None,
            "created_at": aware(a.created_at).isoformat() if a.created_at else None}


def dismiss(db: Session, alert_id: str, user_id: str, dismissed: bool) -> dict:
    """Any member of the group may mark an alert "not relevant", or bring it back."""
    a = db.get(RadarAlert, alert_id)
    if a is None or core_groups.membership(db, a.group_id, user_id) is None:
        raise NotFound("alert not found")
    a.dismissed_at = utcnow() if dismissed else None
    a.dismissed_by = user_id if dismissed else ""
    db.flush()
    fp = db.get(RadarFingerprint, a.fingerprint_id)
    return alert_out(a, keyed.open_label(fp.label) if fp else "")
