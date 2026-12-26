"""Who wrote it: the author list with CRediT roles, each author's own confirmation, and stepping down."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from .common import (
    author_ids,
    authors_of,
    canonical_sha,
    clean,
    is_author,
    locked,
    optional,
    require_author,
    require_group_member,
)
from .manuscripts import OPEN, back_to_draft, latest_version
from .models import PubAuthor, PubManuscript, PubVersion

CREDIT_ROLES = ("Conceptualization", "Data curation", "Formal analysis", "Funding acquisition", "Investigation",
                "Methodology", "Project administration", "Resources", "Software", "Supervision", "Validation",
                "Visualization", "Writing - original draft", "Writing - review & editing")
MAX_AUTHORS = 200


def ledger_rows(db: Session, ms: PubManuscript, subject_id: str | None = None) -> list[dict[str, Any]]:
    """[{user_id, name, roles}] from the group's contribution ledger; [] when it is off or has nothing on record."""
    def go() -> list[dict[str, Any]]:
        from agora.modules.ledger import api as ledger_api

        try:
            st = ledger_api.credit_statement(db, ms.group_id, subject_id or ms.ledger_subject_id or ms.id)
        except HTTPException as e:
            if e.status_code == 403:
                raise
            return []  # nothing logged for this subject
        return [{"user_id": a["user_id"], "name": a.get("name"), "roles": a.get("roles", [])} for a in st.get("authors", [])]

    return optional(go, [])


def sync_authors(db: Session, ms: PubManuscript, user_id: str, manual: list[dict[str, Any]] | None = None,
                 ledger_subject_id: str | None = None) -> list[PubAuthor]:
    """Set the author list, in order. `manual` ([{user_id, roles}]) wins when given; without it the list and the
    CRediT roles come from the contribution ledger. Any change asks every author to confirm again."""
    require_group_member(db, ms, user_id)
    ms = locked(db, ms)
    listed = author_ids(db, ms.id)
    mine = groups.membership(db, ms.group_id, user_id)
    if listed and user_id not in (*listed, ms.created_by) and (mine is None or mine.role != "admin"):
        raise Forbidden("only an author, the person who started the paper or a group admin can change the author list")
    if ms.status not in OPEN:
        raise Conflict("author list is frozen once a preprint is posted")
    rows, source = list(manual or []), "manual"
    if not rows:
        rows, source = ledger_rows(db, ms, ledger_subject_id), "ledger"
        if rows and ledger_subject_id:
            ms.ledger_subject_id = ledger_subject_id
    if not rows:
        raise BadRequest("no ledger entries for this manuscript; supply a manual author list")
    if len(rows) > MAX_AUTHORS:
        raise BadRequest(f"at most {MAX_AUTHORS} authors")
    if len({r["user_id"] for r in rows}) != len(rows):
        raise BadRequest("someone is listed twice")
    old = authors_of(db, ms.id)
    existing = {a.user_id: a for a in old}
    before = [(a.user_id, a.name, list(a.roles)) for a in old]
    for pos, r in enumerate(rows):
        uid = r["user_id"]
        u = db.get(User, uid)
        if u is None or u.is_agent or u.status == "deleted":
            raise BadRequest("authors must be human users")
        a = existing.get(uid)
        if a is None and not groups.is_member(db, ms.group_id, uid):  # an author who left the group may stay listed
            raise BadRequest("authors must be members of the group")
        roles = list(dict.fromkeys(clean(x, 64, "role") for x in r.get("roles") or []))
        if source == "manual" and set(roles) - set(CREDIT_ROLES):
            raise BadRequest("unknown contributor role")
        if a is None:
            a = PubAuthor(manuscript_id=ms.id, user_id=uid, name="")
            db.add(a)
        a.name = (r.get("name") if source == "ledger" else "") or u.display_name or "Unknown"
        a.name, a.roles, a.position, a.source = a.name[:200], roles, pos, source
    keep = {r["user_id"] for r in rows}
    for uid, a in existing.items():
        if uid not in keep:
            db.delete(a)
            if uid and uid != user_id:
                notify(db, uid, "publishing.author_removed", "You are no longer listed as an author",
                       f"Someone in the group took you off the author list of \"{ms.title[:120]}\".", {"manuscript_id": ms.id})
    db.flush()
    after = authors_of(db, ms.id)
    if [(a.user_id, a.name, list(a.roles)) for a in after] != before:
        back_to_draft(db, ms, user_id)
        db.flush()
    return after


def is_confirmed(a: PubAuthor, version_id: str | None) -> bool:
    """Confirmed exactly this version."""
    return a.confirmed_at is not None and a.confirmed_version_id == version_id


def waiting(authors: list[PubAuthor], version_id: str | None) -> list[PubAuthor]:
    """Who still has to confirm. A deleted account cannot be asked; see `listed_on`."""
    return [a for a in authors if a.user_id and not is_confirmed(a, version_id)]


def listed_on(db: Session, authors: list[PubAuthor], v: PubVersion | None) -> list[PubAuthor]:
    """Whose name goes on this version: everyone except people whose account was deleted before they could approve it.
    They stay authors of the versions they approved."""
    gone = {a.confirmed_version_id for a in authors if not a.user_id and a.confirmed_version_id}
    if v is None or all(a.user_id for a in authors):
        return authors
    upto = {i: n for i, n in db.execute(select(PubVersion.id, PubVersion.number).where(PubVersion.id.in_(gone)))} if gone else {}
    return [a for a in authors if a.user_id or upto.get(a.confirmed_version_id or "", 0) >= v.number]


def approval_code(ms: PubManuscript, v: PubVersion | None, authors: list[PubAuthor]) -> str:
    """Stands for everything an author says yes to: text, details, and the names in their order. A page sends back the
    code it was given, so a yes never counts for something changed in the meantime."""
    return canonical_sha({"text": v.sha256 if v else None, "version": v.id if v else None, "title": ms.title,
                          "abstract": ms.abstract, "format": ms.fmt, "keywords": ms.keywords, "license": ms.license,
                          "funding": ms.funding, "references": ms.references,
                          "authors": [[a.user_id, a.name, list(a.roles)] for a in authors]})


def confirm_authorship(db: Session, ms: PubManuscript, user_id: str, approval: str,
                       orcid_consent: bool = False, version_id: str | None = None) -> PubAuthor:
    """`approval` (`approval_code`, required) and `version_id`: what the author read. When the text, the details or the author list
    changed meanwhile they are asked to look again."""
    ms = locked(db, ms)
    a = require_author(db, ms, user_id)
    if ms.status in ("draft", "withdrawn"):
        raise Conflict("this is still a draft; confirm once it is marked as ready" if ms.status == "draft"
                       else "this paper was withdrawn")
    v = latest_version(db, ms.id)
    if v is None or (version_id and version_id != v.id):
        raise Conflict("the text changed since you opened it; read the newest version first")
    if approval != approval_code(ms, v, authors_of(db, ms.id)):
        raise Conflict("the title, details or author list changed since you opened it; look at them again first")
    if not is_confirmed(a, v.id):
        a.confirmed_at, a.confirmed_version_id = utcnow(), v.id
    a.orcid_consent = orcid_consent
    db.flush()
    authors = authors_of(db, ms.id)
    if len(authors) > 1 and not waiting(authors, v.id) and v.doi is None:
        for uid in {x.user_id for x in authors if x.user_id} - {user_id}:
            notify(db, uid, "publishing.all_confirmed", "Every author has confirmed",
                   f"\"{ms.title[:120]}\" can be posted now.", {"manuscript_id": ms.id})
    return a


def step_down(db: Session, ms: PubManuscript, user_id: str) -> None:
    """An author takes themselves off the list. After posting the name is on public record and stays."""
    ms = locked(db, ms)
    a = require_author(db, ms, user_id)
    if ms.status not in OPEN:
        raise Conflict("the paper is posted with your name on it; ask your co-authors to withdraw it instead")
    others = [x.user_id for x in authors_of(db, ms.id) if x.user_id and x.user_id != user_id]
    db.delete(a)
    db.flush()
    back_to_draft(db, ms, user_id)
    for uid in {*others, ms.created_by} - {user_id, ""}:
        if is_author(db, ms.id, uid) or groups.is_member(db, ms.group_id, uid):
            notify(db, uid, "publishing.author_left", "An author stepped down",
                   f"The author list of \"{ms.title[:120]}\" changed. Please check it.", {"manuscript_id": ms.id})
    db.flush()
