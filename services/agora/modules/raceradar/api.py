"""Functions other modules (and the worker) may call."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups

from . import keyed, overlaps, source, watch
from .models import RadarAlert, RadarCursor, RadarFingerprint, RadarOverlap


def run_preprint_watch(db: Session, now: datetime | None = None) -> dict:
    """Daily job (v1): new arXiv preprints vs. active fingerprints. Returns {"checked", "alerts", "failed"}."""
    return watch.run_preprint_watch(db, now)


def retry_preprint_watch(db: Session, now: datetime | None = None) -> dict:
    """Hourly: only the subject areas whose last fetch failed."""
    return watch.run_preprint_watch(db, now, only_failed=True)


def run_overlap_check(db: Session, now: datetime | None = None) -> dict:
    """Daily job (v2): double-blind overlap between opted-in groups. Returns {"overlaps", "expired"}."""
    return overlaps.run_overlap_check(db, now)


def run_daily(db: Session, now: datetime | None = None) -> dict:
    watch.purge_orphans(db)
    return {"preprint": run_preprint_watch(db, now), "overlap": run_overlap_check(db, now)}


PERIODIC_JOBS = [("raceradar.retry_preprints", retry_preprint_watch, 3600)]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """What this member did in Race Radar. The drafts belong to their groups and only tags of them exist."""
    drafts = db.execute(select(RadarFingerprint).where(RadarFingerprint.created_by == user_id)).scalars()
    dismissed = db.execute(select(RadarAlert).where(RadarAlert.dismissed_by == user_id)).scalars()
    answered = db.execute(select(RadarOverlap).where(or_(
        RadarOverlap.consent_a_by == user_id, RadarOverlap.consent_b_by == user_id))).scalars()
    return {
        "drafts_added": [{"group_id": f.group_id, "label": keyed.open_label(f.label), "subject_areas": f.categories,
                          "matched_with_other_groups": f.blind, "deleted": not f.active,
                          "added_at": f.created_at} for f in drafts],
        "alerts_marked_not_relevant": [{"group_id": a.group_id, "title": keyed.open_paper(a.paper).get("title"),
                                        "at": a.dismissed_at} for a in dismissed],
        "matches_answered": [{"group_id": o.group_a if o.consent_a_by == user_id else o.group_b,
                              "agreed": o.consent_a if o.consent_a_by == user_id else o.consent_b,
                              "found_at": o.detected_at} for o in answered],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    """Remove the member's name from what their groups keep; remove the data of groups they were the last person in."""
    mine = set(db.execute(select(RadarFingerprint.group_id).where(RadarFingerprint.created_by == user_id)).scalars())
    mine |= {g.id for g in core_groups.groups_of(db, user_id)}
    for gid in mine:
        if not [u for u in core_groups.member_ids(db, gid, humans_only=True) if u != user_id]:
            watch.purge_group(db, gid)
    for f in db.execute(select(RadarFingerprint).where(RadarFingerprint.created_by == user_id)).scalars():
        f.created_by = ""
    for a in db.execute(select(RadarAlert).where(RadarAlert.dismissed_by == user_id)).scalars():
        a.dismissed_by = ""
    for o in db.execute(select(RadarOverlap).where(or_(
            RadarOverlap.consent_a_by == user_id, RadarOverlap.consent_b_by == user_id))).scalars():
        o.consent_a_by = "" if o.consent_a_by == user_id else o.consent_a_by
        o.consent_b_by = "" if o.consent_b_by == user_id else o.consent_b_by
    db.flush()


def stats(db: Session) -> dict[str, Any]:
    """Counts only (no ids, no content): is Race Radar useful, and are its alerts believed?"""
    from sqlalchemy import func

    def n(model: type, *where: Any) -> int:
        return db.execute(select(func.count()).select_from(model).where(*where)).scalar_one()

    groups = db.execute(select(func.count(func.distinct(RadarFingerprint.group_id))).where(
        RadarFingerprint.active.is_(True))).scalar_one()
    by_status = dict(db.execute(select(RadarOverlap.status, func.count()).group_by(RadarOverlap.status)).all())
    return {"groups_watching": groups, "drafts": n(RadarFingerprint, RadarFingerprint.active.is_(True)),
            "alerts": n(RadarAlert), "alerts_not_relevant": n(RadarAlert, RadarAlert.dismissed_at.is_not(None)),
            # how this server gets preprints: False = the declared stand-in, no real watch (AGORA_INTEGRATIONS_LIVE)
            "preprints_live": not source.get_source().fake,
            "areas_failing": n(RadarCursor, RadarCursor.failed.is_(True)),
            "areas_cut_short": n(RadarCursor, RadarCursor.cut_short.is_(True)),
            "matches": sum(by_status.values()), "matches_both_agreed": by_status.get("revealed", 0)}
