"""Functions other modules may call."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import badges, erasure, manuscripts
from .authors import is_confirmed
from .common import authors_of
from .models import PubAuthor, PubManuscript, PubReview

SOURCES = {"manyhands": "Many Hands"}  # source_kind -> the feature's name as members know it


def manuscript_status(db: Session, manuscript_id: str) -> dict[str, Any]:
    """Public-safe status summary ({} when unknown): status, doi, round, author confirmations, review count, badges."""
    ms = db.get(PubManuscript, manuscript_id)
    if ms is None:
        return {}
    authors, v = authors_of(db, ms.id), manuscripts.latest_version(db, ms.id)
    n_reviews = len(db.execute(select(PubReview.id).where(PubReview.manuscript_id == ms.id)).all())
    return {"manuscript_id": ms.id, "group_id": ms.group_id, "title": ms.title, "status": ms.status, "doi": ms.doi,
            "round": ms.round, "authors": len(authors), "authors_confirmed": sum(1 for a in authors if is_confirmed(a, v.id if v else None)),
            "reviews": n_reviews, "badges": [b["kind"] for b in badges.current(db, ms)]}


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return erasure.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    erasure.delete_user_data(db, user_id)


def manuscript_facts(db: Session, manuscript_id: str) -> dict[str, Any]:
    """Facts for a group's own story (used by makingof): ledger subject, versions with seal ids and times, review events.
    No reviewer identities. {} when unknown. Callers must have checked the caller's group membership."""
    from .common import seal_time
    from .models import PubVersion

    ms = db.get(PubManuscript, manuscript_id)
    if ms is None:
        return {}
    vs = db.execute(select(PubVersion).where(PubVersion.manuscript_id == ms.id).order_by(PubVersion.number)).scalars()
    revs = db.execute(select(PubReview).where(PubReview.manuscript_id == ms.id).order_by(PubReview.created_at)).scalars()
    return {
        "manuscript_id": ms.id, "group_id": ms.group_id, "title": ms.title, "status": ms.status, "doi": ms.doi,
        "ledger_subject_id": ms.ledger_subject_id or ms.id,
        "author_ids": [a.user_id for a in authors_of(db, ms.id) if a.user_id],
        "versions": [{"id": v.id, "number": v.number, "sha256": v.sha256, "at": v.created_at.isoformat(), "note": v.note,
                      "seal_id": v.seal_id, "seal_at": seal_time(db, v.seal_id), "doi": v.doi} for v in vs],
        "reviews": [{"id": r.id, "round": r.round, "recommendation": r.recommendation, "at": r.created_at.isoformat()}
                    for r in revs],
    }


def create_manuscript_shell(db: Session, user_id: str, title: str, *, group_id: str | None, authors: list[dict[str, Any]],
                            source_kind: str, source_id: str, abstract: str = "") -> dict[str, Any] | None:
    """A draft manuscript seeded from another module's finished work (e.g. a released Many Hands study).

    It lives in `group_id` (the caller's group; `user_id` must be a member) with `ledger_subject_id = source_id`, so
    the ledger credit logged for that work drives `sync_authors` later. `authors` is the proposed order
    ([{user_id, ...}]); members of the group become author rows now, the others are listed in the first draft for
    the group to invite (manuscript authors must be group members). Returns {id, group_id, authors_added,
    authors_pending} or None when there is no group to put it in."""
    from agora.core.models import User

    if not group_id:
        return None
    ms = manuscripts.create(db, user_id, group_id, title or "Untitled", abstract=abstract, ledger_subject_id=source_id)
    from agora.core import groups as core_groups

    added: list[str] = []
    pending: list[str] = []
    lines = [f"# {ms.title}", "", f"Draft started from your group's finished work in Agora ({SOURCES.get(source_kind, source_kind)}).", "", "## Proposed authors (in order)"]
    for a in authors:
        uid = a.get("user_id")
        u = db.get(User, uid) if uid else None
        if u is None or u.is_agent:
            continue
        member = core_groups.is_member(db, group_id, u.id)
        lines.append(f"- {u.display_name or 'Unknown'}{' (' + a['lab'] + ')' if a.get('lab') else ''}"
                     f"{'' if member else ' (not yet in this group)'}")
        if member and u.id not in added:
            db.add(PubAuthor(manuscript_id=ms.id, user_id=u.id, name=(u.display_name or "Unknown")[:200], position=len(added),
                             roles=[], source="manual"))
            added.append(u.id)
        elif not member:
            pending.append(u.id)
    db.flush()
    manuscripts.add_version(db, ms.id, user_id, "\n".join(lines), f"created from {SOURCES.get(source_kind, source_kind)}")
    return {"id": ms.id, "group_id": group_id, "authors_added": added, "authors_pending": pending}


def on_late_side_effect(db: Session, kind: str, payload: dict[str, Any]) -> None:
    """The deposit was asked for before Publishing was switched off for a long time: it is not sent on its own any more,
    the author presses "try again" (core/release_resume.py)."""
    from . import deposits
    from .models import PubDeposit

    dep = db.get(PubDeposit, str(payload.get("deposit_id", ""))) if kind == deposits.KIND else None
    if dep is not None and dep.status == "sending":
        dep.status, dep.error = "failed", "Posting was paused before this was sent. You can try again."
        db.flush()
