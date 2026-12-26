"""Functions other modules may call (agreed names in CLAUDE.md)."""
from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from . import answers as _answers
from . import exposure as _exposure
from . import fingerprint as _fp
from . import newfit as _newfit
from . import overlap as _overlap
from . import recognition as _recognition
from . import service as _service
from . import textsim as _textsim
from .models import Collision, CollisionOptIn, Exposure, Fingerprint, Outcome, Saved

log = logging.getLogger("agora.matching")


def refresh_fingerprint(db: Session, user_id: str) -> None:
    _fp.refresh(db, user_id)


def fingerprint_vector(db: Session, user_id: str) -> list[float] | None:
    """The member's own text vector as the active embedder makes it (a stale one is rebuilt first); None: nothing to go
    by. It counts their private imports, so use it only to rank what that same member is shown."""
    if _fp.get_fingerprint(db, user_id) is None:
        return None
    fp = _fp.current(db, user_id)
    vec = _textsim.own_vector(fp) if fp is not None else None
    return list(vec) if vec else None


def similarity(db: Session, a: str, b: str) -> float:
    """Cosine of two members' text. 0.0 also means "unknown": no fingerprint, too little text, or one not rebuilt yet."""
    fa, fb = _fp.get_fingerprint(db, a), _fp.get_fingerprint(db, b)
    return _textsim.pair_cosine(fa, fb) if fa is not None and fb is not None else 0.0


def similarities(db: Session, a: str, others: Iterable[str]) -> dict[str, float]:
    """`similarity(db, a, b)` for many `b`, in two queries."""
    ids = {b for b in others if b}
    out = dict.fromkeys(ids, 0.0)
    fa = _fp.get_fingerprint(db, a) if ids else None
    if fa is None:
        return out
    for fb in db.execute(select(Fingerprint).where(Fingerprint.user_id.in_(ids))).scalars():
        out[fb.user_id] = _textsim.pair_cosine(fa, fb)
    return out


def search_people(db: Session, text: str, exclude_user_ids=(), limit: int = 20, viewer_id: str | None = None,
                  basis: str | None = None) -> list[dict]:
    """[{user_id, score, why}] best first; only active human users with a fingerprint who did not
    turn "appear in search" off (fails closed: nobody when the setting cannot be read). Pass `viewer_id` (the asker):
    younger members are then shown only to other younger members and to adults who share a group with them; without
    it younger members are left out. With a viewer, candidates come from public fields only (typed queries cannot
    probe hidden fields); pass basis="matching" for queries built from the viewer's own profile. `why` names only
    what the viewer may see (audit N4)."""
    return _service.search_people(db, text, exclude_user_ids=exclude_user_ids, limit=limit, viewer_id=viewer_id,
                                  basis=basis)


def reindex_stale(db: Session, limit: int = 200) -> dict:
    """Job: rebuild fingerprints made in another way than new ones are (an older version, other word rules, another
    model: textsim.index_version), in batches after an upgrade. Until then they take no part in text matching."""
    from agora.jobs import each_item

    rows = db.execute(select(Fingerprint.user_id).where(Fingerprint.index_version != _textsim.index_version())
                      .limit(limit)).scalars().all()
    for uid in rows:
        with each_item(db, "matching.reindex_stale"):
            _fp.refresh(db, uid)
    return {"reindexed": len(rows)}


PERIODIC_JOBS = [("matching.reindex_stale", reindex_stale, 60), ("matching.exposure_purge", _exposure.purge, 86400),
                 ("matching.new_fit", _newfit.run, 3600)]


def fields_of(db: Session, user_id: str) -> set[str]:
    fp = _fp.get_fingerprint(db, user_id)
    return set(fp.fields or []) if fp is not None else set()


def recognised_by_coauthors(db: Session, user_id: str) -> bool:
    """False when the member opted out of being recognised by co-authors: another module must then not tell anyone
    that they share a co-author or a paper with this member (recognition.py)."""
    return not _recognition.opted_out(db, user_id)


def new_fit_wanted(db: Session, user_id: str) -> bool:
    """Is the notice about new people who fit on for this member now? Notifications asks again before it sends one."""
    return _newfit.wanted(db, user_id)


def coauthor_conflict(db: Session, candidate_id: str, other_ids: Iterable[str], label: str) -> str | None:
    """For conflict-of-interest checks (settleit, escrow, blindvalidation, publishing): the reason `candidate_id` is
    not independent of `other_ids` (called `label` in the text) because of shared co-authors, or None.
    The reason is always the same neutral sentence, also when the record cannot be read (fails closed). A sentence of
    its own for members who opted out of being recognised by co-authors would say that they did."""
    neutral = f"could not be confirmed as independent of {label}"
    try:
        from agora.modules.integrations import api as integrations

        mine = set(integrations.coauthor_keys(db, candidate_id) or ())
        tied = any(mine & set(integrations.coauthor_keys(db, other) or ()) for other in other_ids) if mine else False
    except Exception as exc:  # noqa: BLE001 - "cannot check" is never "no conflict"
        log.warning("co-author conflict check failed: %s", type(exc).__name__)
        return neutral
    return neutral if tied else None


def suggestion_times(db: Session) -> list[tuple[str, datetime]]:
    """(member id, when) for each time a member acted on a suggestion (saved, skipped, asked to connect), for the anonymous launch totals (staffaudit/launch.py).
    Never whom it was about. That a member only looked at suggestions is not recorded anywhere, on purpose."""
    kinds = ("save", "skip", "request_sent")
    return [(u, at) for u, at in db.execute(select(Outcome.user_id, Outcome.created_at).where(Outcome.kind.in_(kinds)))]


def export_user_data(db: Session, user_id: str) -> dict:
    """Everything matching stores about a person (GDPR export). The raw vector is omitted (derived data)."""
    fp = _fp.get_fingerprint(db, user_id)
    outcomes = db.execute(select(Outcome).where(Outcome.user_id == user_id)).scalars().all()
    saved = db.execute(select(Saved).where(Saved.user_id == user_id)).scalars().all()
    optin = db.execute(select(CollisionOptIn).where(CollisionOptIn.user_id == user_id)).scalar_one_or_none()
    cols = db.execute(
        select(Collision).where(or_(Collision.user_a == user_id, Collision.user_b == user_id))
    ).scalars().all()
    shown = db.execute(select(Exposure).where(Exposure.user_id == user_id)).scalars().all()
    return {
        # Only when the exposure cap is on: in how many members' lists the person appeared, per week (never whose).
        "shown_in_lists": {e.week: e.shown for e in shown},
        "answers": _answers.export_for(db, user_id),
        "overlap_shown_on_cards": _overlap.export_for(db, user_id),
        "recognised_by_coauthors": recognised_by_coauthors(db, user_id),
        "fingerprint": None if fp is None else {
            k: getattr(fp, k) for k in
            ("fields", "methods", "topics", "keywords", "goals", "languages", "career_stage", "n_works")
        },
        # When there was first enough in the profile to match on, and the member's own "new people" notice.
        "profile_ready_since": fp.ready_at.isoformat() if fp is not None and fp.ready_at else None,
        "new_fit_notice": _newfit.export_for(db, user_id),
        "outcomes": [{"other_id": o.other_id, "kind": o.kind, "at": o.created_at.isoformat()} for o in outcomes],
        "saved": [s.other_id for s in saved],
        "collision_opt_in": bool(optin and optin.opted_in),
        "collisions": [
            {"week": c.week, "other_id": c.user_b if c.user_a == user_id else c.user_a, "bridge": c.bridge}
            for c in cols
        ],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    _fp.delete_for(db, user_id)
    db.execute(delete(Outcome).where(or_(Outcome.user_id == user_id, Outcome.other_id == user_id)))
    db.execute(delete(Saved).where(or_(Saved.user_id == user_id, Saved.other_id == user_id)))
    db.execute(delete(CollisionOptIn).where(CollisionOptIn.user_id == user_id))
    db.execute(delete(Collision).where(or_(Collision.user_a == user_id, Collision.user_b == user_id)))
    _exposure.delete_for(db, user_id)
    _answers.delete_for(db, user_id)
    _recognition.delete_for(db, user_id)
    _overlap.delete_for(db, user_id)
    _newfit.delete_for(db, user_id)
    db.flush()
