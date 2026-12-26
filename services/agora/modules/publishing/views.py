"""What members see of a manuscript: the page, the list, one version, and what changed between two versions."""
from __future__ import annotations

import difflib
import os
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import NotFound
from agora.core.models import GroupMember

from . import clients, deposits, doi, manuscripts
from .authors import approval_code, is_confirmed, waiting
from .common import STATEMENT, authors_of, group_names, names
from .models import PubAuthor, PubManuscript, PubVersion

DIFF_LINES = 4000


def journals_enabled() -> bool:
    return os.environ.get("AGORA_FLAG_JOURNALS", "0") == "1"


def _allowed(db: Session, ms: PubManuscript, uid: str, member: bool, author: PubAuthor | None, latest: PubVersion | None,
             pending: list[str], sending: bool) -> list[str]:
    """What this person can do now. The screens show exactly these; every rule is enforced again by the action."""
    s, can = ms.status, []
    sub = manuscripts.active_submission(db, ms.id)
    if s in manuscripts.OPEN and not sending:
        if member:
            can += ["edit", "set_authors"]
            can += ["reopen"] if s == "ready" else ([] if manuscripts.missing_for_ready(db, ms) else ["mark_ready"])
        if author:
            can.append("step_down")
        if member and manuscripts.may_delete(db, ms, uid):
            can.append("delete")
    if member and s in manuscripts.VERSIONABLE and not sending:
        can.append("add_version")
    if author and s not in ("draft", "withdrawn"):
        if latest is not None and not is_confirmed(author, latest.id):
            can.append("confirm")
        if s not in ("accepted", "published") and latest is not None and not latest.doi and not pending and not sending:
            can.append("post")
    if member and s in ("preprint_posted", "under_review", "reviewed") and sub is None:
        can.append("invite")
    if member and s == "under_review":
        can.append("close_round")
    if member and s == "reviewed" and (sub is None or sub.status == "revise"):
        can.append("revise")
    if author and s == "reviewed" and sub is None and latest is not None and latest.doi and journals_enabled():
        can.append("submit_journal")
    if author and s in manuscripts.POSTED and s != "published":
        can.append("withdraw")
    if member and s in manuscripts.POSTED:
        can.append("claim_badge")
    if member and s != "withdrawn":
        can.append("figures")
    return can


def _version(v: PubVersion, people: dict[str, str], with_content: bool = False) -> dict[str, Any]:
    return {"id": v.id, "number": v.number, "sha256": v.sha256, "seal_id": v.seal_id, "doi": v.doi,
            "is_test": doi.is_test(v.doi), "note": v.note, "created_at": v.created_at.isoformat(),
            "created_by_name": people.get(v.created_by, "Former member"), "words": len(v.content.split()),
            **({"content": v.content} if with_content else {})}


def manuscript_view(db: Session, ms: PubManuscript, with_content: bool = False, viewer_id: str = "",
                    human: bool = True) -> dict[str, Any]:
    vs = manuscripts.versions(db, ms.id)
    latest = vs[-1] if vs else None
    authors = authors_of(db, ms.id)
    people = names(db, {v.created_by for v in vs})
    pending = [a.name for a in waiting(authors, latest.id if latest else None)]
    out: dict[str, Any] = {
        "id": ms.id, "group_id": ms.group_id, "title": ms.title, "abstract": ms.abstract, "format": ms.fmt,
        "keywords": ms.keywords, "license": ms.license, "funding": ms.funding, "references": ms.references,
        "status": ms.status, "doi": ms.doi, "is_test": doi.is_test(ms.doi), "round": ms.round,
        "withdrawn_reason": ms.withdrawn_reason,
        "authors": [{"user_id": a.user_id, "name": a.name, "roles": a.roles, "source": a.source,
                     "confirmed": is_confirmed(a, latest.id if latest else None), "gone": not a.user_id} for a in authors],
        "approval": approval_code(ms, latest, authors),
        "versions": [_version(v, people, with_content) for v in vs],
        "statement": STATEMENT,
    }
    if viewer_id:
        me = next((a for a in authors if a.user_id == viewer_id), None)
        member = groups.is_member(db, ms.group_id, viewer_id)
        rows = deposits.deposits_of(db, ms.id)
        sending = any(d.status == "sending" for d in rows)
        out |= {
            "group_name": group_names(db, {ms.group_id}).get(ms.group_id, ""), "waiting_for": pending,
            "missing": manuscripts.missing_for_ready(db, ms) if ms.status == "draft" else [],
            "me": {"member": member, "author": me is not None, "orcid_consent": bool(me and me.orcid_consent)},
            "can": _allowed(db, ms, viewer_id, member, me, latest, pending, sending) if human else [],
            "deposits": [deposits.deposit_view(d) for d in rows], "zenodo_ready": deposits.zenodo_ready(),
            "doi_ready": doi.available(), "orcid_ready": clients.get_orcid() is not None,
            "journals_enabled": journals_enabled(),
        }
    return out


def list_for(db: Session, user_id: str, group_id: str | None = None) -> list[dict[str, Any]]:
    """Manuscripts of one group, or of every group the member is in plus those they are an author of."""
    if group_id:
        groups.require_member(db, group_id, user_id)
        where: Any = PubManuscript.group_id == group_id
    else:
        in_groups = select(GroupMember.group_id).where(GroupMember.user_id == user_id, GroupMember.left_at.is_(None))
        by_me = select(PubAuthor.manuscript_id).where(PubAuthor.user_id == user_id)
        where = or_(PubManuscript.group_id.in_(in_groups), PubManuscript.id.in_(by_me))
    rows = list(db.scalars(select(PubManuscript).where(where).order_by(PubManuscript.updated_at.desc()).limit(200)))
    ids = [m.id for m in rows]
    if not ids:
        return []
    newest: dict[str, tuple[int, str]] = {}
    for mid, n, vid in db.execute(select(PubVersion.manuscript_id, PubVersion.number, PubVersion.id).where(PubVersion.manuscript_id.in_(ids))):
        if n > newest.get(mid, (0, ""))[0]:
            newest[mid] = (n, vid)
    authors: dict[str, list[PubAuthor]] = {i: [] for i in ids}
    for a in db.scalars(select(PubAuthor).where(PubAuthor.manuscript_id.in_(ids)).order_by(PubAuthor.position)):
        authors[a.manuscript_id].append(a)
    called = group_names(db, {m.group_id for m in rows})
    out = []
    for m in rows:
        n, vid = newest.get(m.id, (0, None))
        mine = next((a for a in authors[m.id] if a.user_id == user_id), None)
        out.append({
            "id": m.id, "title": m.title, "status": m.status, "license": m.license, "format": m.fmt, "round": m.round,
            "group_id": m.group_id, "group_name": called.get(m.group_id, ""), "doi": m.doi, "is_test": doi.is_test(m.doi),
            "updated_at": m.updated_at.isoformat(), "version": n, "authors": [a.name for a in authors[m.id]],
            "confirmed": sum(1 for a in authors[m.id] if is_confirmed(a, vid)), "i_am_author": mine is not None,
            "needs_my_confirmation": bool(mine and m.status not in ("draft", "withdrawn") and vid and not is_confirmed(mine, vid)),
        })
    return out


def get_version(db: Session, ms: PubManuscript, number: int) -> PubVersion:
    v = db.scalar(select(PubVersion).where(PubVersion.manuscript_id == ms.id, PubVersion.number == number))
    if v is None:
        raise NotFound("version not found")
    return v


def version_view(db: Session, ms: PubManuscript, number: int) -> dict[str, Any]:
    v = get_version(db, ms, number)
    return {**_version(v, names(db, {v.created_by}), with_content=True), "format": ms.fmt}


def download_name(ms: PubManuscript, number: int) -> str:
    """An ASCII file name made from the title."""
    slug = "-".join("".join(c if c.isascii() and c.isalnum() else " " for c in ms.title).split())[:60].lower() or "manuscript"
    return f"{slug}-v{number}.{'md' if ms.fmt == 'markdown' else 'tex'}"


def diff(db: Session, ms: PubManuscript, old: int, new: int) -> dict[str, Any]:
    """Line by line: [{op: same|add|del|skip, text}] with three unchanged lines around each change."""
    a, b = (get_version(db, ms, n).content.splitlines() for n in (old, new))
    if len(a) + len(b) > 2 * DIFF_LINES:
        return {"old": old, "new": new, "too_long": True, "lines": [], "added": 0, "removed": 0}
    lines: list[dict[str, str]] = []
    for i, group in enumerate(difflib.SequenceMatcher(None, a, b, autojunk=len(a) > 1000).get_grouped_opcodes(3)):
        if i or group[0][1] > 0:
            lines.append({"op": "skip", "text": ""})
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                lines += [{"op": "same", "text": t} for t in a[i1:i2]]
                continue
            lines += [{"op": "del", "text": t} for t in a[i1:i2]]
            lines += [{"op": "add", "text": t} for t in b[j1:j2]]
    return {"old": old, "new": new, "too_long": False, "lines": lines,
            "added": sum(x["op"] == "add" for x in lines), "removed": sum(x["op"] == "del" for x in lines)}

