"""The preprint watch (v1): new public preprints against each group's fingerprints, and the daily housekeeping."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.jobs import commit_point

from . import client, keyed, people, scoring
from .models import RadarAlert, RadarCursor, RadarFingerprint, RadarRun
from .service import aware, forget
from .source import SourceDown, get_source

log = logging.getLogger("agora.raceradar")

# A paper's date is when it was submitted; it is announced one to four days later, so every run looks back this far
# (alerts are unique per group and paper, so looking twice costs nothing).
LOOKBACK = timedelta(days=5)
MAX_BACK = timedelta(days=21)  # after a long outage
MAX_ALERTS_PER_GROUP_PER_RUN = 10
MAX_WHY = 8


def _cursor(db: Session, category: str) -> RadarCursor:
    row = db.execute(select(RadarCursor).where(RadarCursor.category == category)).scalar_one_or_none()
    if row is None:
        row = RadarCursor(category=category)
        try:
            with db.begin_nested():
                db.add(row)
        except IntegrityError:
            row = db.execute(select(RadarCursor).where(RadarCursor.category == category)).scalar_one()
    return row


def _groups_by_category(db: Session, key_name: str) -> dict[str, list[RadarFingerprint]]:
    out: dict[str, list[RadarFingerprint]] = {}
    usable: dict[str, bool] = {}
    for fp in db.execute(select(RadarFingerprint).where(RadarFingerprint.active.is_(True),
                                                        RadarFingerprint.scheme == 2,
                                                        RadarFingerprint.key_name == key_name)).scalars():
        if usable.setdefault(fp.group_id, people.watching(db, fp.group_id)):
            for c in fp.categories or []:
                out.setdefault(c, []).append(fp)
    return out


def _paper_tags(key: bytes, paper: dict) -> tuple[dict[str, str], set[str]]:
    """({word tag: public word}, pair tags) for one public preprint."""
    texts = (str(paper.get("title") or ""), str(paper.get("abstract") or ""))
    found = {keyed.tag(key, client.keyword_hash(w)): w for t in texts for w in client.words(t)}
    return found, set(keyed.tags(key, client.phrase_hashes(*texts)))


def _match(db: Session, key: bytes, papers: list[dict], fps: list[RadarFingerprint], sent: dict[str, int]) -> None:
    sets = {f.id: (set(f.keyword_hashes or []), set(f.phrase_hashes or [])) for f in fps}
    for paper in papers:
        public_id = str(paper.get("arxiv_id") or paper.get("doi") or paper.get("url") or paper.get("title", ""))
        paper_key = keyed.tag(key, public_id[:300])
        words, pairs = _paper_tags(key, paper)
        best: dict[str, tuple[float, RadarFingerprint]] = {}
        for fp in fps:
            s = scoring.close(*sets[fp.id], set(words), pairs, scoring.PREPRINT_THRESHOLD, scoring.PREPRINT_MIN_SHARED)
            if s and s > best.get(fp.group_id, (0.0, fp))[0]:
                best[fp.group_id] = (s, fp)
        for gid, (_, fp) in best.items():
            if sent.get(gid, 0) >= MAX_ALERTS_PER_GROUP_PER_RUN:
                continue
            if db.execute(select(RadarAlert.id).where(RadarAlert.group_id == gid,
                                                      RadarAlert.paper_key == paper_key)).first():
                continue
            public = {k: paper.get(k) for k in ("title", "authors", "url", "arxiv_id", "doi", "year")}
            why = sorted((words[t] for t in sets[fp.id][0] & set(words)), key=lambda w: (-len(w), w))[:MAX_WHY]
            try:
                with db.begin_nested():
                    db.add(RadarAlert(group_id=gid, fingerprint_id=fp.id, paper_key=paper_key,
                                      paper=keyed.seal_paper(public), why=keyed.seal_json(why)))
            except IntegrityError:
                continue
            sent[gid] = sent.get(gid, 0) + 1


def run_preprint_watch(db: Session, now: datetime | None = None, only_failed: bool = False) -> dict:
    """Fetch each watched category and alert the groups it is close to; one notification per group per run."""
    now = now or utcnow()
    keyed.rekey_legacy(db)
    key_name, key = keyed.tag_key(db)
    commit_point(db)  # a new key must not wait for the first download: adding a draft needs it too
    by_cat = _groups_by_category(db, key_name)
    source = get_source()
    checked, sent, failed, short = 0, {}, [], []  # type: ignore[var-annotated]
    for cat, fps in sorted(by_cat.items()):
        cursor = _cursor(db, cat)
        if only_failed and not cursor.failed:
            continue
        since = (aware(cursor.fetched_at) if cursor.fetched_at else now) - LOOKBACK
        try:
            papers = source.fetch(cat, max(since, now - MAX_BACK))
        except SourceDown as exc:
            log.warning("preprint source unavailable for %s (%s); will retry", cat, exc)
            cursor.failed = True
            failed.append(cat)
            commit_point(db)
            continue
        checked += len(papers)
        before = dict(sent)
        _match(db, key, papers, fps, sent)
        cursor.fetched_at, cursor.failed = now, False
        cursor.cut_short = cat in source.cut_short
        if cursor.cut_short:
            log.warning("too many preprints in %s for one run: the older ones were not looked at", cat)
            short.append(cat)
        for gid, n in sent.items():
            new = n - before.get(gid, 0)
            if new:
                title = "A new preprint looks close to your work" if new == 1 else f"{new} new preprints look close to your work"
                people.tell(db, gid, "raceradar.preprint", title, "Only your group sees this.", "alerts")
        commit_point(db)  # alerts, their notification and the cursor move together
    if not only_failed:
        db.add(RadarRun(kind="preprint", ran_at=now, checked=checked))
    db.flush()
    return {"checked": checked, "alerts": sum(sent.values()), "failed": failed, "cut_short": short}


def purge_orphans(db: Session) -> int:
    """Forget the drafts of groups that no longer have anyone in them (or no longer exist)."""
    gone = 0
    alive: dict[str, bool] = {}
    for fp in db.execute(select(RadarFingerprint).where(RadarFingerprint.active.is_(True))).scalars():
        if not alive.setdefault(fp.group_id, bool(people.humans(db, fp.group_id))):
            forget(db, fp)
            gone += 1
    db.flush()
    return gone


def purge_group(db: Session, group_id: str) -> None:
    """A group that is gone: its drafts and alerts are removed, and its name on its matches. The match itself stays for
    the other side, waiting until its window ends as if nobody had answered (a match that vanishes would say more)."""
    from .models import RadarOverlap

    for model in (RadarAlert, RadarFingerprint):
        for row in db.execute(select(model).where(model.group_id == group_id)).scalars():
            db.delete(row)
    for ov in db.execute(select(RadarOverlap).where(or_(RadarOverlap.group_a == group_id,
                                                        RadarOverlap.group_b == group_id))).scalars():
        a_side = ov.group_a == group_id
        if (ov.group_b if a_side else ov.group_a).startswith("gone:"):
            db.delete(ov)
            continue
        nobody = f"gone:{uuid.uuid4().hex}"
        if a_side:
            ov.group_a, ov.fingerprint_a, ov.consent_a, ov.consent_a_by = nobody, nobody, None, ""
        else:
            ov.group_b, ov.fingerprint_b, ov.consent_b, ov.consent_b_by = nobody, nobody, None, ""
        ov.status = "closed"
    db.flush()
