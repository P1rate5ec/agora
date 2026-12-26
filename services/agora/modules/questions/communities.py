"""Communities (Agora's subreddits, a/<slug>). The founder 2026-12-10: like Reddit, in the launch core, each with its own
admins, and every community approved by Agora staff before it goes live.

- A member requests a community (slug, name, description, rules, fields): status `pending`. Only the requester and
  staff see it. Staff approve or reject it with a note (`review`); the requester is notified. Staff can suspend an
  approved community (it and its questions disappear from lists) and lift that.
- The requester becomes its `owner`. Owners and admins edit description and rules (after approval a change of name,
  description or rules waits for staff again, the approved text staying live: audit P2-8), add or remove admins (only members
  who joined, and only people they may reach), remove or restore posts in it (never what staff removed), and ban or
  unban members from posting, answering and voting in it. Bans can be made from a post, so an anonymous writer is
  banned without the admin learning who they are.
- Joining is open for approved communities. Member counts are public (as on Reddit); who joined is not.
"""
from __future__ import annotations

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
from .scripts import address, address_ok, community_url

RESERVED = frozenset({"agora", "admin", "admins", "staff", "mod", "mods", "moderator", "moderators", "official", "help",
                      "support", "security", "all", "home", "popular", "new", "everyone", "system", "null", "undefined"})
MAX_PENDING = 3


def _check_text(*texts: str) -> None:
    from .service import _check_text as check

    check(*texts)


def _checked_name(db: Session, slug: str, name: str) -> str:
    """Not a name of Agora itself, and not one that reads the same as another community's."""
    from agora.modules.moderation.api import check_name
    from agora.modules.profile.api import name_skeleton

    name = check_name(name)
    same = name_skeleton(name)
    if any(name_skeleton(other) == same for other in db.scalars(select(QuestionCommunity.name).where(
            QuestionCommunity.slug != slug, QuestionCommunity.status != "rejected"))):
        raise Conflict("another community already has this name, or one that looks the same")
    return name


def get(db: Session, slug: str) -> QuestionCommunity | None:
    return db.scalar(select(QuestionCommunity).where(QuestionCommunity.slug == address(slug)))


def _taken(db: Session, slug: str) -> bool:
    """An address that is in use, or that reads the same as one that is."""
    from agora.modules.profile.api import name_skeleton

    wanted = name_skeleton(slug)
    return any(name_skeleton(other) == wanted for other in db.scalars(select(QuestionCommunity.slug)))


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
    if c is None or c.status != "approved" or role_of(db, c.slug, user_id) is None:
        raise NotFound("community not found") if c is None or c.status != "approved" else Forbidden("community admins only")
    return c


def joined(db: Session, user_id: str) -> set[str]:
    return set(db.scalars(select(QuestionCommunityJoin.slug).where(QuestionCommunityJoin.user_id == user_id)))


def approved_slugs(db: Session) -> set[str]:
    return set(db.scalars(select(QuestionCommunity.slug).where(QuestionCommunity.status == "approved")))


# ---------------------------------------------------------------- request, review
def request(db: Session, user_id: str, slug: str, name: str, description: str, rules: str,
            fields: list[str]) -> QuestionCommunity:
    from agora.modules.profile.api import name_skeleton

    from .service import _rate, clean_fields

    if not address_ok(slug or ""):
        raise BadRequest("the address must be 3 to 40 lower-case letters, digits or single hyphens, "
                         "with each word in one alphabet")
    slug = address(slug)
    if name_skeleton(slug) in {name_skeleton(r) for r in RESERVED}:
        raise BadRequest("that address is reserved")
    name, description, rules = name.strip(), description.strip(), rules.strip()
    if len(name) < 3:
        raise BadRequest("give the community a name of at least 3 characters")
    name = _checked_name(db, slug, name)
    if _taken(db, slug):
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
               {"slug": c.slug, "url": community_url(c.slug)})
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
    if status == "edits":  # approved communities with a change of text waiting (audit P2-8)
        rows = db.scalars(select(QuestionCommunity).where(QuestionCommunity.status.in_(("approved", "suspended")))
                          .order_by(QuestionCommunity.updated_at))
        return [c for c in rows if c.pending_edit]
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
    from .service import _rate, clean_fields

    c = require_admin(db, slug, user_id)
    _check_text(name or "", description or "", rules or "")
    _rate(db, user_id, "admin")
    if name is not None and len(name.strip()) < 3:
        raise BadRequest("give the community a name of at least 3 characters")
    if name is not None and name.strip() != c.name:
        name = _checked_name(db, c.slug, name.strip())
    given = {k: v.strip() for k, v in (("name", name), ("description", description), ("rules", rules)) if v is not None}
    text = {k: v for k, v in given.items() if v != getattr(c, k)}
    if c.pending_edit and any(k in c.pending_edit for k in given if k not in text):
        # Review L3: setting a field back to its live text withdraws that part of a change waiting for staff.
        left = {k: v for k, v in c.pending_edit.items() if k not in given or k in text}
        c.pending_edit = left if any(k in left for k in ("name", "description", "rules")) else None
    if text and c.status == "approved":
        # Audit P2-8: staff approved the text that is live; a change waits for them again (the old text stays live).
        c.pending_edit = {**(c.pending_edit or {}), **text, "by": user_id, "at": utcnow().isoformat()}
    else:
        for k, v in text.items():
            setattr(c, k, v)
    if fields is not None:
        c.fields = clean_fields(fields)
    db.flush()
    return c


def review_edit(db: Session, staff_id: str, slug: str, approve: bool, note: str) -> QuestionCommunity:
    """Staff accept or turn down an admin's pending change of name, description or rules (audit P2-8)."""
    c = get(db, slug)
    if c is None:
        raise NotFound("community not found")
    edit_ = dict(c.pending_edit or {})
    if not edit_:
        raise Conflict("this community has no change waiting for review")
    if approve:
        for k in ("name", "description", "rules"):
            if k in edit_:
                setattr(c, k, edit_[k])
    c.pending_edit = None
    c.reviewed_by, c.reviewed_at = staff_id, utcnow()
    db.flush()
    if edit_.get("by"):
        notify(db, edit_["by"], "questions.community",
               f"Your change to a/{c.slug} is live" if approve else f"Your change to a/{c.slug} was not approved",
               note.strip()[:300] or ("Agora staff approved it." if approve else "See the community rules."),
               {"slug": c.slug, "url": community_url(c.slug)})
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
               {"slug": c.slug, "url": community_url(c.slug)})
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

    slug = require_admin(db, slug, user_id).slug
    _check_text(reason)  # the reason is shown to the author (audit P2-9)
    from .service import _rate

    _rate(db, user_id, "admin")
    row = _row_in(db, slug, kind, target_id)
    if row.removed_by == "staff":
        raise Forbidden("Agora staff removed this; only staff can restore it")
    return set_removed(db, kind, target_id, removed, f"Removed by a/{slug} admins: {reason}"[:200], "community")


# Bans live in community_bans.py (audit P2-3).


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
    out.update({"id": c.id, "rules": c.rules, "created_at": c.created_at.isoformat() if c.created_at else None,
                "banned": is_banned(db, c.slug, user_id)})
    if out["role"]:
        if c.pending_edit:
            out["pending_edit"] = {k: c.pending_edit[k] for k in ("name", "description", "rules", "at")
                                   if k in c.pending_edit}
        out["admins"] = [{"user_id": r.user_id, "role": r.role,
                          "display_name": (db.get(User, r.user_id).display_name if db.get(User, r.user_id) else "")}
                         for r in admins(db, c.slug)]
    return out


def staff_card(db: Session, c: QuestionCommunity) -> dict[str, Any]:
    u = db.get(User, c.created_by) if c.created_by else None
    return {"slug": c.slug, "name": c.name, "description": c.description, "rules": c.rules, "fields": c.fields,
            "status": c.status, "created_by": c.created_by, "requester_name": u.display_name if u else "",
            "created_at": c.created_at.isoformat() if c.created_at else None, "review_note": c.review_note,
            "pending_edit": dict(c.pending_edit) if c.pending_edit else None}
