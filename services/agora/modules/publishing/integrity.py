"""Local integrity screening: text overlap, duplicate figures, reference checks. No outside service is called.

`screen(db, ms, version)` returns {"similarity", "figures", "references", "flags", "scope"}. Results are advice for
a human editor, not a verdict; an outside service (Crossref Similarity Check, paper-mill screens) can still be
added through `clients.IntegrityScreen` and is reported separately as `external`.
"""
from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, defer

from agora.core.errors import BadRequest, NotFound

from . import integrity_figures as figs
from . import integrity_refs as refs
from . import integrity_text as text
from .common import authors_of, limit, optional
from .models import PubFigure, PubManuscript, PubVersion

OVERLAP_FLAG = 0.25  # share of this manuscript's shingles found in one earlier manuscript
CORPUS_LIMIT = 500
FIGURE_LIMIT = 20_000
MAX_FIGURE_BYTES = 10_000_000
MAX_FIGURES = 50


def add_figure(db: Session, ms: PubManuscript, user_id: str, filename: str, data: bytes) -> PubFigure:
    if not data or len(data) > MAX_FIGURE_BYTES:
        raise BadRequest("image missing or larger than 10 MB")
    limit(db, user_id, "figure", 100)
    n = len(db.execute(select(PubFigure.id).where(PubFigure.manuscript_id == ms.id)).all())
    if n >= MAX_FIGURES:
        raise BadRequest("too many figures")
    try:
        d = figs.describe(data)
    except figs.BadImage as e:
        raise BadRequest(str(e)) from e
    row = PubFigure(manuscript_id=ms.id, filename=(filename.replace("\x00", "").strip() or "figure")[:200], sha256=hashlib.sha256(data).hexdigest(),
                    phash=str(d["phash"]), width=int(d["width"]), height=int(d["height"]), uploaded_by=user_id)  # type: ignore[call-overload]
    db.add(row)
    db.flush()
    return row


def list_figures(db: Session, ms: PubManuscript) -> list[dict[str, Any]]:
    rows = db.scalars(select(PubFigure).where(PubFigure.manuscript_id == ms.id).order_by(PubFigure.created_at))
    return [{"id": f.id, "filename": f.filename, "width": f.width, "height": f.height} for f in rows]


def remove_figure(db: Session, ms: PubManuscript, figure_id: str) -> None:
    f = db.get(PubFigure, figure_id)
    if f is None or f.manuscript_id != ms.id:
        raise NotFound("figure not found")
    db.delete(f)
    db.flush()


def _signature(v: PubVersion) -> dict[str, Any]:
    if not v.signature or v.signature.get("m") != text.METHOD:
        v.signature = text.signature(v.content)
    return v.signature


def _may_name(o: PubManuscript, ms: PubManuscript) -> bool:
    return o.group_id == ms.group_id or o.doi is not None


def similarity(db: Session, ms: PubManuscript, version: PubVersion, for_editor: bool = False) -> dict[str, Any]:
    """Compare against the newest version of manuscripts started before this one: the group's own and posted ones.
    Another group's unposted draft is private: authors are not told that anything like it exists; an editor learns
    that there is an overlap, never with what. Signatures are stored, so only new texts cost anything."""
    mine = _signature(version)
    newest = (select(PubVersion.manuscript_id, func.max(PubVersion.number).label("n"))
              .group_by(PubVersion.manuscript_id).subquery())
    q = (select(PubManuscript, PubVersion).join(newest, newest.c.manuscript_id == PubManuscript.id)
         .join(PubVersion, and_(PubVersion.manuscript_id == PubManuscript.id, PubVersion.number == newest.c.n))
         .where(PubManuscript.id != ms.id, PubManuscript.created_at <= ms.created_at))
    if not for_editor:
        q = q.where(or_(PubManuscript.group_id == ms.group_id, PubManuscript.doi.is_not(None)))
    matches: list[dict[str, Any]] = []
    n = 0
    for o, v in db.execute(q.options(defer(PubVersion.content)).order_by(PubManuscript.created_at.desc()).limit(CORPUS_LIMIT)):
        n += 1
        theirs = _signature(v)
        if not mine["n"] or not theirs["n"]:
            continue
        j = text.jaccard_estimate(mine["sig"], theirs["sig"])
        c = text.containment_estimate(j, mine["n"], theirs["n"])
        if c >= 0.1:
            named = _may_name(o, ms)
            matches.append({"manuscript_id": o.id if named else None, "same_group": o.group_id == ms.group_id,
                            "title": o.title[:200] if named else "An unposted manuscript of another group",
                            "jaccard": round(j, 3), "contained": round(c, 3)})
    db.flush()
    matches.sort(key=lambda m: -m["contained"])
    top = matches[0]["contained"] if matches else 0.0
    return {"status": "flagged" if top >= OVERLAP_FLAG else "ok", "compared_with": n, "max_overlap": top,
            "matches": matches[:10], "method": f"{text.SHINGLE}-word shingles, {text.PERMS}-permutation MinHash",
            "note": "Only manuscripts already in Agora are compared; this is not a web-wide plagiarism check."}


def figures(db: Session, ms: PubManuscript, for_editor: bool = False) -> dict[str, Any]:
    mine = list(db.execute(select(PubFigure).where(PubFigure.manuscript_id == ms.id)).scalars())
    q = (select(PubFigure.filename, PubFigure.phash, PubManuscript).join(PubManuscript, PubManuscript.id == PubFigure.manuscript_id)
         .where(PubFigure.manuscript_id != ms.id))
    if not for_editor:
        q = q.where(or_(PubManuscript.group_id == ms.group_id, PubManuscript.doi.is_not(None)))
    known = [(f"{name} in \"{o.title[:120]}\"" if _may_name(o, ms) else "a figure in an unposted manuscript of another group", h)
             for name, h, o in db.execute(q.order_by(PubFigure.created_at.desc()).limit(FIGURE_LIMIT))] if mine else []
    dups: list[dict[str, Any]] = []
    for i, f in enumerate(mine):
        for label, d in figs.find_matches(f.phash, known)[:10]:
            dups.append({"figure": f.filename, "matches": label, "distance": d, "scope": "other_manuscript"})
        for g in mine[i + 1:]:
            d = figs.distance(f.phash, g.phash)
            if d <= figs.MATCH_BITS:
                dups.append({"figure": f.filename, "matches": g.filename, "distance": d, "scope": "same_manuscript"})
    return {"status": "flagged" if dups else "ok", "count": len(mine), "duplicates": dups,
            "method": "64-bit DCT perceptual hash", "note": "Detects reuse and mild edits, not heavy manipulation."}


def references(db: Session, ms: PubManuscript) -> dict[str, Any]:
    authors = authors_of(db, ms.id)

    def own_works() -> set[str]:
        from agora.modules.integrations import api as integ

        return {d for a in authors if a.user_id for w in integ.works_for(db, a.user_id) if (d := w.get("doi"))}

    return refs.check(list(ms.references or []), [a.name for a in authors], optional(own_works, set()))


def screen(db: Session, ms: PubManuscript, version: PubVersion, for_editor: bool = False) -> dict[str, Any]:
    sim, fg, rf = similarity(db, ms, version, for_editor), figures(db, ms, for_editor), references(db, ms)
    flags = [f"similarity:{sim['max_overlap']}"] if sim["status"] == "flagged" else []
    flags += ["duplicate_figure"] if fg["status"] == "flagged" else []
    flags += rf["flags"]
    return {"similarity": sim, "figures": fg, "references": rf, "flags": flags, "scope": "local"}
