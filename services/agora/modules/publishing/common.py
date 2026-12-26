"""Shared helpers: optional cross-module calls, access checks, canonical hashing, text cleaning, limits."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, TypeVar

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.models import Group, User
from agora.core.notify import notify
from agora.core.release_gate import FeatureUnavailable

from .models import PubAuthor, PubManuscript

T = TypeVar("T")
STATEMENT = ("Posting a preprint or a review on Agora is open publication, not a patent, not legal advice and not "
             "a peer-review guarantee. Agora is not (yet) an indexed publisher.")
GONE = "Former member"  # shown for people whose account was deleted


def optional(fn: Callable[[], T], default: T) -> T:
    """Call another module that this one can do without: `default` when it is missing or switched off. Real errors
    are not hidden."""
    try:
        return fn()
    except (ImportError, FeatureUnavailable):
        return default


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_sha(obj: Any) -> str:
    return sha256_text(json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str))


def clean(text: str, limit: int, what: str = "text", required: bool = False) -> str:
    """Trimmed text without NUL characters (the database refuses them), refused when too long or blank."""
    out = (text or "").replace("\x00", "").strip()
    if required and not any(c.isprintable() and not c.isspace() for c in out):
        raise BadRequest(f"{what} required")
    if len(out) > limit:
        raise BadRequest(f"{what} is too long (at most {limit} characters)")
    return out


def clean_list(items: list[str] | None, count: int, length: int, what: str) -> list[str]:
    out = [c for c in (clean(i, length, what) for i in (items or [])) if c]
    if len(out) > count:
        raise BadRequest(f"too many {what} (at most {count})")
    return out


def check_words(*texts: str) -> None:
    """Refuse abusive wording. Only the word list and classifier count: reviews may well cite many links."""
    from agora.modules.moderation import api as moderation

    for t in texts:
        reasons = moderation.check_text(t)[1] if t else []
        if any(r.startswith(("wordlist:", "classifier:")) for r in reasons):
            raise BadRequest("this text contains wording that Agora does not allow")


def limit(db: Session, user_id: str, action: str, n: int, seconds: int = 3600) -> None:
    from agora.modules.moderation import api as moderation

    if not moderation.allow_action(db, user_id, f"publishing.{action}", n, seconds):
        raise HTTPException(status_code=429, detail="you have done this many times in a short while; try again later")


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def get_manuscript(db: Session, manuscript_id: str) -> PubManuscript:
    ms = db.get(PubManuscript, manuscript_id)
    if ms is None:
        raise NotFound("manuscript not found")
    return ms


def lock(db: Session, model: type[T], row_id: str, what: str = "manuscript") -> T:
    """The row, read fresh and locked until the transaction ends, so two people acting at once are put in order."""
    row = db.execute(select(model).where(model.id == row_id).with_for_update()  # type: ignore[attr-defined]
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if row is None:
        raise NotFound(f"{what} not found")
    return row


def locked(db: Session, ms: PubManuscript) -> PubManuscript:
    db.flush()
    return lock(db, PubManuscript, ms.id)


def require_group_member(db: Session, ms: PubManuscript, user_id: str) -> None:
    """Non-members get 404 (no existence leak)."""
    if not groups.is_member(db, ms.group_id, user_id):
        raise NotFound("manuscript not found")


def require_reader(db: Session, ms: PubManuscript, user_id: str, what: str = "manuscript") -> None:
    """Group members, and listed authors who have left the group (they must be able to confirm or step down).
    `what`: the thing that was asked for, so that the refusal reads the same as for one that does not exist."""
    if not groups.is_member(db, ms.group_id, user_id) and not is_author(db, ms.id, user_id):
        raise NotFound(f"{what} not found")


def authors_of(db: Session, manuscript_id: str) -> list[PubAuthor]:
    return list(db.execute(select(PubAuthor).where(PubAuthor.manuscript_id == manuscript_id)
                           .order_by(PubAuthor.position)).scalars())


def author_ids(db: Session, manuscript_id: str) -> set[str]:
    """Authors with an account (a deleted account leaves the printed name with an empty user id)."""
    return {a.user_id for a in authors_of(db, manuscript_id) if a.user_id}


def is_author(db: Session, manuscript_id: str, user_id: str) -> bool:
    return bool(user_id) and db.scalar(select(PubAuthor.id).where(
        PubAuthor.manuscript_id == manuscript_id, PubAuthor.user_id == user_id).limit(1)) is not None


def require_author(db: Session, ms: PubManuscript, user_id: str) -> PubAuthor:
    a = next((x for x in authors_of(db, ms.id) if x.user_id == user_id), None)
    if a is None:
        raise Forbidden("only a listed author can do this")
    return a


def names(db: Session, user_ids: set[str]) -> dict[str, str]:
    ids = {u for u in user_ids if u}
    rows = db.execute(select(User.id, User.display_name, User.status).where(User.id.in_(ids))).all() if ids else []
    return {i: GONE if status == "deleted" else (name or "Unknown") for i, name, status in rows}


def user_name(db: Session, user_id: str) -> str:
    return names(db, {user_id}).get(user_id, GONE)


def group_names(db: Session, ids: set[str]) -> dict[str, str]:
    rows = db.execute(select(Group.id, Group.name).where(Group.id.in_(ids))).all() if ids else []
    return {i: n for i, n in rows}


def tell_authors(db: Session, ms: PubManuscript, kind: str, title: str, body: str, *, but: str | None = None,
                 **data: Any) -> None:
    for uid in sorted(author_ids(db, ms.id) - {but or ""}):
        notify(db, uid, f"publishing.{kind}", title, body, {"manuscript_id": ms.id, **data})


def seal(db: Session, owner_id: str, sha: str, kind: str, meta: dict[str, Any]) -> str | None:
    """Seal a hash via seal.api; None when the seal module is unavailable."""
    def go() -> str | None:
        from agora.modules.seal import api as seal_api

        return seal_api.seal_hash(db, owner_id, sha, kind, meta)["seal_id"]

    return optional(go, None)


def seal_time(db: Session, seal_id: str | None) -> str | None:
    def go() -> str | None:
        from agora.modules.seal import api as seal_api

        s = seal_api.get_seal(db, seal_id or "")
        return (s or {}).get("timestamp", {}).get("at") if s else None

    return optional(go, None) if seal_id else None
