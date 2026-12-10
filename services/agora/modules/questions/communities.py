"""Communities (Agora's subreddits, a/<slug>). the founder 2026-12-10: like Reddit, in the launch core, each with its own
admins, and every community approved by Agora staff before it goes live.

- A member requests a community (slug, name, description, rules, fields): status `pending`. Only the requester and
  staff see it. Staff approve or reject it with a note (`review`); the requester is notified. Staff can suspend an
  approved community (it and its questions disappear from lists) and lift that.
- The requester becomes its `owner`. Owners and admins edit description and rules, add or remove admins (only members
  who joined, and only people they may reach), remove or restore posts in it (never what staff removed), and ban or
  unban members from posting, answering and voting in it. Bans can be made from a post, so an anonymous writer is
  banned without the admin learning who they are.
- Joining is open for approved communities. Member counts are public (as on Reddit); who joined is not.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from .models import (
    Question,
    QuestionCommunity,
    QuestionCommunityBan,
    QuestionCommunityJoin,
    QuestionCommunityRole,
    QuestionPost,
)
from .rules import may_reach

SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
RESERVED = frozenset({"agora", "admin", "admins", "staff", "mod", "mods", "moderator", "moderators", "official", "help",
                      "support", "security", "all", "home", "popular", "new", "everyone", "system", "null", "undefined"})
MAX_PENDING = 3


def _check_text(*texts: str) -> None:
    from .service import _check_text as check

    check(*texts)


def get(db: Session, slug: str) -> QuestionCommunity | None:
    return db.scalar(select(QuestionCommunity).where(QuestionCommunity.slug == (slug or "").lower()))


def role_of(db: Session, slug: str, user_id: str) -> str | None:
    return db.scalar(select(QuestionCommunityRole.role).where(QuestionCommunityRole.slug == slug,
                                                              QuestionCommunityRole.user_id == user_id))


def is_banned(db: Session, slug: str | None, user_id: str) -> bool:
    if not slug:
        return False
    return db.scalar(select(func.count()).select_from(QuestionCommunityBan).where(
        QuestionCommunityBan.slug == slug, QuestionCommunityBan.user_id == user_id)) > 0


def is_staff(db: Session, user_id: str, roles: frozenset[str] | set[str] = frozenset()) -> bool:
    if {"admin", "moderator"} & set(roles):
        return True
    u = db.get(User, user_id)
    return bool(u and u.is_admin)


def visible(db: Session, c: QuestionCommunity | None, user_id: str, staff: bool = False) -> bool:
    if c is None:
        return False
    return c.status == "approved" or staff or c.created_by == user_id


def require_visible(db: Session, slug: str, user_id: str, staff: bool = False) -> QuestionCommunity:
    c = get(db, slug)
    if not visible(db, c, user_id, staff):
        raise NotFound("community not found")
    assert c is not None
    return c


def require_admin(db: Session, slug: str, user_id: str) -> QuestionCommunity:
    c = get(db, slug)
    if c is None or c.status != "approved" or role_of(db, slug, user_id) is None:
        raise NotFound("community not found") if c is None or c.status != "approved" else Forbidden("community admins only")
    return c


def joined(db: Session, user_id: str) -> set[str]:
    return set(db.scalars(select(QuestionCommunityJoin.slug).where(QuestionCommunityJoin.user_id == user_id)))


def approved_slugs(db: Session) -> set[str]:
    return set(db.scalars(select(QuestionCommunity.slug).where(QuestionCommunity.status == "approved")))


# ---------------------------------------------------------------- request, review
def request(db: Session, user_id: str, slug: str, name: str, description: str, rules: str,
            fields: list[str]) -> QuestionCommunity:
    from .service import _rate, clean_fields

    slug = (slug or "").strip().lower()
    if not SLUG.match(slug) or "--" in slug:
        raise BadRequest("the address must be 3 to 40 lower-case letters, digits or single hyphens")
    if slug in RESERVED:
        raise BadRequest("that address is reserved")
    name, description, rules = name.strip(), description.strip(), rules.strip()
    if len(name) < 3:
        raise BadRequest("give the community a name of at least 3 characters")
    if get(db, slug) is not None:
        raise Conflict("that address is taken")
    pending = db.scalar(select(func.count()).select_from(QuestionCommunity).where(
        QuestionCommunity.created_by == user_id, QuestionCommunity.status == "pending")) or 0
    if pending >= MAX_PENDING:
        raise BadRequest(f"you already have {MAX_PENDING} communities waiting for review")
    _check_text(name, description, rules)
    _rate(db, user_id, "community")
    c = QuestionCommunity(slug=slug, name=name, description=description, rules=rules, fields=clean_fields(fields),
                          created_by=user_id, status="pending")
    db.add(c)
    db.add(QuestionCommunityRole(slug=slug, user_id=user_id, role="owner", added_by=user_id))
    db.flush()
    return c


def review(db: Session, staff_id: str, slug: str, approve: bool, note: str) -> QuestionCommunity:
    c = get(db, slug)
    if c is None:
        raise NotFound("community not found")
    if c.status not in ("pending", "rejected"):
        raise Conflict(f"this community is {c.status}")
    c.status = "approved" if approve else "rejected"
    c.reviewed_by, c.reviewed_at, c.review_note = staff_id, utcnow(), note.strip()[:500]
    db.flush()
    if approve and c.created_by:
        set_joined(db, c.created_by, c.slug, True, rate=False)
    if c.created_by:
        notify(db, c.created_by, "questions.community",
               f"a/{c.slug} is approved" if approve else f"a/{c.slug} was not approved",
               "It is live: members can find, join and post in it." if approve else (c.review_note or "See the note from Agora staff."),
               {"slug": c.slug, "url": f"/questions?c={c.slug}"})
    return c


def suspend(db: Session, slug: str, on: bool, note: str, staff_id: str) -> QuestionCommunity:
    c = get(db, slug)
    if c is None or c.status not in ("approved", "suspended"):
        raise NotFound("community not found")
    c.status = "suspended" if on else "approved"
    c.reviewed_by, c.reviewed_at, c.review_note = staff_id, utcnow(), note.strip()[:500]
    db.flush()
    return c


def queue(db: Session, status: str = "pending") -> list[QuestionCommunity]:
    return list(db.scalars(select(QuestionCommunity).where(QuestionCommunity.status == status)
                           .order_by(QuestionCommunity.created_at)))


# ---------------------------------------------------------------- membership
def set_joined(db: Session, user_id: str, slug: str, on: bool, rate: bool = True) -> dict[str, Any]:
    from .service import _rate

    c = get(db, slug)
    if c is None or (c.status != "approved" and not (c.created_by == user_id and not on)):
        raise NotFound("community not found")
    if rate:
        _rate(db, user_id, "join")
    row = db.scalar(select(QuestionCommunityJoin).where(QuestionCommunityJoin.slug == c.slug,
                                                        QuestionCommunityJoin.user_id == user_id))
    if on and row is None:
        db.add(QuestionCommunityJoin(slug=c.slug, user_id=user_id))
    elif not on and row is not None:
        db.delete(row)
    db.flush()
    c.member_count = db.scalar(select(func.count()).select_from(QuestionCommunityJoin).where(
        QuestionCommunityJoin.slug == c.slug)) or 0
    db.flush()
    return {"slug": c.slug, "joined": on, "members": c.member_count}


# ---------------------------------------------------------------- admin tools
def edit(db: Session, user_id: str, slug: str, name: str | None, description: str | None, rules: str | None,
         fields: list[str] | None) -> QuestionCommunity:
    from .service import clean_fields

    c = require_admin(db, slug, user_id)
    _check_text(name or "", description or "", rules or "")
    if name is not None:
        if len(name.strip()) < 3:
            raise BadRequest("give the community a name of at least 3 characters")
        c.name = name.strip()
    if description is not None:
        c.description = description.strip()
    if rules is not None:
        c.rules = rules.strip()
    if fields is not None:
        c.fields = clean_fields(fields)
    db.flush()
    return c


def admins(db: Session, slug: str) -> list[QuestionCommunityRole]:
    return list(db.scalars(select(QuestionCommunityRole).where(QuestionCommunityRole.slug == slug)
                           .order_by(QuestionCommunityRole.created_at)))


def add_admin(db: Session, user_id: str, slug: str, target_id: str) -> QuestionCommunityRole:
    c = require_admin(db, slug, user_id)
    if db.scalar(select(QuestionCommunityJoin.id).where(QuestionCommunityJoin.slug == c.slug,
                                                        QuestionCommunityJoin.user_id == target_id)) is None:
        raise BadRequest("only members who joined the community can become its admins")
    target = db.get(User, target_id)
    if target is None or target.is_agent or not may_reach(db, user_id, target_id):
        raise NotFound("member not found")
    row = db.scalar(select(QuestionCommunityRole).where(QuestionCommunityRole.slug == c.slug,
                                                        QuestionCommunityRole.user_id == target_id))
    if row is None:
        row = QuestionCommunityRole(slug=c.slug, user_id=target_id, role="admin", added_by=user_id)
        db.add(row)
        db.flush()
        notify(db, target_id, "questions.community", f"You are now an admin of a/{c.slug}", c.name,
               {"slug": c.slug, "url": f"/questions?c={c.slug}"})
    return row


def remove_admin(db: Session, user_id: str, slug: str, target_id: str) -> None:
    c = require_admin(db, slug, user_id)
    row = db.scalar(select(QuestionCommunityRole).where(QuestionCommunityRole.slug == c.slug,
                                                        QuestionCommunityRole.user_id == target_id))
    if row is None:
        raise NotFound("admin not found")
    if row.role == "owner" and target_id != user_id:
        raise Forbidden("the owner can only step down themselves")
    if row.role == "owner" and len(admins(db, c.slug)) == 1:
        raise BadRequest("add another admin before you step down")
    if row.role == "owner":  # hand ownership to the longest-serving admin
        nxt = next(r for r in admins(db, c.slug) if r.user_id != target_id)
        nxt.role = "owner"
    db.delete(row)
    db.flush()


def _row_in(db: Session, slug: str, kind: str, target_id: str) -> Question | QuestionPost:
    row = db.get(Question if kind == "question" else QuestionPost, target_id)
    q = row if isinstance(row, Question) else (db.get(Question, row.question_id) if row is not None else None)
    if row is None or q is None or q.community != slug or row.status == "deleted":
        raise NotFound("not found")
    return row


def moderate(db: Session, user_id: str, slug: str, kind: str, target_id: str, removed: bool,
             reason: str) -> dict[str, Any]:
    """Community admins remove or restore content in their community. Staff removals are not theirs to undo."""
    from .service import set_removed

    require_admin(db, slug, user_id)
    row = _row_in(db, slug, kind, target_id)
    if row.removed_by == "staff":
        raise Forbidden("Agora staff removed this; only staff can restore it")
    return set_removed(db, kind, target_id, removed, f"Removed by a/{slug} admins: {reason}"[:200], "community")


def ban(db: Session, user_id: str, slug: str, kind: str, target_id: str, reason: str) -> dict[str, Any]:
    """Ban the writer of a post or question from this community, without telling the admin who an anonymous writer is."""
    require_admin(db, slug, user_id)
    row = _row_in(db, slug, kind, target_id)
    if not row.author_id:
        raise NotFound("not found")
    if row.author_id == user_id or role_of(db, slug, row.author_id) is not None:
        raise Forbidden("admins can't ban themselves or other admins")
    existing = db.scalar(select(QuestionCommunityBan).where(QuestionCommunityBan.slug == slug,
                                                            QuestionCommunityBan.user_id == row.author_id))
    if existing is None:
        existing = QuestionCommunityBan(slug=slug, user_id=row.author_id, reason=reason.strip()[:300], banned_by=user_id,
                                        from_anonymous=bool(row.anonymous))
        db.add(existing)
        db.flush()
        notify(db, row.author_id, "questions.community", f"You can no longer post in a/{slug}",
               existing.reason or "The community's admins banned you from posting there.",
               {"slug": slug, "url": f"/questions?c={slug}"})
    return {"ban_id": existing.id, "slug": slug}


def bans(db: Session, user_id: str, slug: str) -> list[dict[str, Any]]:
    require_admin(db, slug, user_id)
    out = []
    for b in db.scalars(select(QuestionCommunityBan).where(QuestionCommunityBan.slug == slug)
                        .order_by(QuestionCommunityBan.created_at.desc())):
        u = db.get(User, b.user_id)
        name = "Anonymous member" if b.from_anonymous else (u.display_name if u else "Former member")
        out.append({"ban_id": b.id, "display_name": name, "reason": b.reason, "created_at": b.created_at.isoformat()})
    return out


def unban(db: Session, user_id: str, slug: str, ban_id: str) -> None:
    require_admin(db, slug, user_id)
    b = db.get(QuestionCommunityBan, ban_id)
    if b is None or b.slug != slug:
        raise NotFound("ban not found")
    db.delete(b)
    db.flush()


# ---------------------------------------------------------------- shapes
def card(db: Session, c: QuestionCommunity, user_id: str, joined_set: set[str] | None = None,
         counts: dict[str, int] | None = None) -> dict[str, Any]:
    js = joined_set if joined_set is not None else joined(db, user_id)
    out: dict[str, Any] = {"slug": c.slug, "name": c.name, "description": c.description, "fields": list(c.fields or []),
                           "status": c.status, "members": c.member_count, "joined": c.slug in js,
                           "questions": (counts or {}).get(c.slug, 0), "role": role_of(db, c.slug, user_id),
                           "from_profile": False}
    if c.created_by == user_id and c.status != "approved":
        out["review_note"] = c.review_note
    return out


def full(db: Session, c: QuestionCommunity, user_id: str) -> dict[str, Any]:
    out = card(db, c, user_id)
    out.update({"rules": c.rules, "created_at": c.created_at.isoformat() if c.created_at else None,
                "banned": is_banned(db, c.slug, user_id)})
    if out["role"]:
        out["admins"] = [{"user_id": r.user_id, "role": r.role,
                          "display_name": (db.get(User, r.user_id).display_name if db.get(User, r.user_id) else "")}
                         for r in admins(db, c.slug)]
    return out


def staff_card(db: Session, c: QuestionCommunity) -> dict[str, Any]:
    u = db.get(User, c.created_by) if c.created_by else None
    return {"slug": c.slug, "name": c.name, "description": c.description, "rules": c.rules, "fields": c.fields,
            "status": c.status, "created_by": c.created_by, "requester_name": u.display_name if u else "",
            "created_at": c.created_at.isoformat() if c.created_at else None, "review_note": c.review_note}
