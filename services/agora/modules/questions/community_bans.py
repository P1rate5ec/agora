"""Community bans (audit P2-3, P2-9). A community's admins ban the writer of a question or post from posting there,
without learning who an anonymous writer is:

- every ban request creates a fresh handle (`QuestionCommunityBanHandle`) and returns its id, so banning from an
  anonymous post and then from a named post of the same person gives two unrelated ids, and the ban list grows by
  one either way;
- the person stays banned (`QuestionCommunityBan`, keyed by the real id, never shown to admins) while any live handle
  for them remains; lifting one handle lifts only that ban;
- banning from an ANONYMOUS item written by an admin of the community (or by the banning admin) answers exactly like
  any other ban (201 and a handle), but the handle is inert (admins can't ban admins) and staff get a report instead;
  a NAMED item by an admin is still refused (the admin can see who wrote it, so nothing is revealed);
- admin actions share the `admin` rate limit, reasons go through `moderation.api.check_text`, and the banned member
  gets at most one ban notice per community a day.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import Forbidden, NotFound
from agora.core.models import User
from agora.core.notify import notify

from .communities import _row_in, require_admin, role_of
from .models import QuestionCommunity, QuestionCommunityBan, QuestionCommunityBanHandle
from .scripts import community_url

log = logging.getLogger(__name__)
ANON = "Anonymous member"


def admin_guard(db: Session, user_id: str, slug: str, *texts: str) -> None:
    """Rate limit and text screen for every community-admin action."""
    from .service import _check_text, _rate

    _check_text(*texts)
    _rate(db, user_id, "admin")


def _escalate(db: Session, kind: str, target_id: str, slug: str, author_id: str) -> None:
    """Review H1: tell staff an admin tried to ban another admin's anonymous writing. Filed as a SYSTEM report
    (never under the acting admin's name: their "my reports" list or export would show that the anonymous writer is
    an admin). The target is bound here, on the server."""
    try:
        from agora.modules.moderation import api as mod

        mod.system_report(db, "question" if kind == "question" else "question_post", target_id, "other",
                          f"a/{slug}: a community admin asked to ban the writer of an anonymous item, who is an admin "
                          "of that community (the ban was made inert)", target_user_id=author_id)
    except Exception:  # noqa: BLE001 - never change the answer the admin sees
        log.warning("could not escalate an inert community ban to staff")


def _notify_once_a_day(db: Session, user_id: str, slug: str, reason: str) -> None:
    from agora.modules.moderation import api as mod

    if mod.allow_action(db, user_id, f"questions.ban_notice.{slug}", 1, 86400):
        notify(db, user_id, "questions.community", f"You can no longer post in a/{slug}",
               reason or "The community's admins banned you from posting there.",
               {"slug": slug, "url": community_url(slug)})


def adopt_legacy(db: Session, slug: str) -> None:
    """Review M1: a ban made before handles existed (migration c8e3f1a5d2b9) gets its own handle, with the ban's own
    id, so it keeps its place in the list and keeps the member banned when a later handle for them is lifted.
    Migration e7c3a9d5b1f2 does this for every community; this covers rows written by an older release since."""
    handled = set(db.scalars(select(QuestionCommunityBanHandle.user_id).where(
        QuestionCommunityBanHandle.slug == slug)))
    for b in db.scalars(select(QuestionCommunityBan).where(QuestionCommunityBan.slug == slug)):
        if b.user_id not in handled:
            db.add(QuestionCommunityBanHandle(id=b.id, slug=slug, user_id=b.user_id, source_kind="legacy",
                                              reason=b.reason, banned_by=b.banned_by, from_anonymous=b.from_anonymous,
                                              inert=False, created_at=b.created_at))
            handled.add(b.user_id)
    db.flush()


def _lock(db: Session, slug: str) -> None:
    """Review M3: ban, unban and the legacy adoption run one at a time per community (a row lock on Postgres; SQLite
    serializes writers). Without it two bans of the same person raced into the unique ban row (a 500 next to a 201
    tells the admin two posts share a writer) and an unban racing a ban could lift the new ban."""
    db.execute(select(QuestionCommunity.id).where(QuestionCommunity.slug == slug).with_for_update())


def _ban_row(db: Session, slug: str, author: str, reason: str, by: str, anonymous: bool) -> bool:
    """Insert the member's ban row unless it exists; True when this call created it. A savepoint absorbs a
    duplicate that slipped past the lock (never a 500)."""
    if db.scalar(select(QuestionCommunityBan.id).where(QuestionCommunityBan.slug == slug,
                                                       QuestionCommunityBan.user_id == author)) is not None:
        return False
    try:
        with db.begin_nested():
            db.add(QuestionCommunityBan(slug=slug, user_id=author, reason=reason, banned_by=by,
                                        from_anonymous=anonymous))
            db.flush()
    except IntegrityError:
        return False
    return True


def ban(db: Session, user_id: str, slug: str, kind: str, target_id: str, reason: str) -> dict[str, Any]:
    c = require_admin(db, slug, user_id)
    reason = reason.strip()[:300]
    admin_guard(db, user_id, c.slug, reason)  # its rate-limit lock first, then the community's (same order as unban)
    _lock(db, c.slug)
    adopt_legacy(db, c.slug)
    row = _row_in(db, c.slug, kind, target_id)
    if not row.author_id:
        raise NotFound("not found")
    author, anonymous = row.author_id, bool(row.anonymous)
    is_admin = author == user_id or role_of(db, c.slug, author) is not None
    if is_admin and not anonymous:
        raise Forbidden("admins can't ban themselves or other admins")
    handle = QuestionCommunityBanHandle(slug=c.slug, user_id=author, source_kind=kind, source_id=target_id,
                                        reason=reason, banned_by=user_id, from_anonymous=anonymous, inert=is_admin)
    db.add(handle)
    db.flush()
    if is_admin:
        if author != user_id:
            _escalate(db, kind, target_id, c.slug, author)
        return {"ban_id": handle.id, "slug": c.slug}
    if _ban_row(db, c.slug, author, reason, user_id, anonymous):
        _notify_once_a_day(db, author, c.slug, reason)
    return {"ban_id": handle.id, "slug": c.slug}


def _name(db: Session, user_id: str, anonymous: bool) -> str:
    if anonymous:
        return ANON
    u = db.get(User, user_id)
    return u.display_name if u else "Former member"


def bans(db: Session, user_id: str, slug: str) -> list[dict[str, Any]]:
    c = require_admin(db, slug, user_id)
    _lock(db, c.slug)
    adopt_legacy(db, c.slug)
    return [{"ban_id": h.id, "display_name": _name(db, h.user_id, h.from_anonymous), "reason": h.reason,
             "created_at": h.created_at.isoformat()}
            for h in db.scalars(select(QuestionCommunityBanHandle).where(QuestionCommunityBanHandle.slug == c.slug)
                                .order_by(QuestionCommunityBanHandle.created_at.desc(), QuestionCommunityBanHandle.id))]


def unban(db: Session, user_id: str, slug: str, ban_id: str) -> None:
    c = require_admin(db, slug, user_id)
    admin_guard(db, user_id, c.slug)
    _lock(db, c.slug)
    adopt_legacy(db, c.slug)
    h = db.get(QuestionCommunityBanHandle, ban_id)
    if h is not None and h.slug == c.slug:
        target = h.user_id
        db.delete(h)
        db.flush()
        live = db.scalar(select(QuestionCommunityBanHandle.id).where(
            QuestionCommunityBanHandle.slug == c.slug, QuestionCommunityBanHandle.user_id == target,
            QuestionCommunityBanHandle.inert.is_(False)))
        if live is None:
            for b in db.scalars(select(QuestionCommunityBan).where(QuestionCommunityBan.slug == c.slug,
                                                                   QuestionCommunityBan.user_id == target)):
                db.delete(b)
        db.flush()
        return
    b = db.get(QuestionCommunityBan, ban_id)
    if b is None or b.slug != c.slug:
        raise NotFound("ban not found")
    db.delete(b)
    db.flush()
