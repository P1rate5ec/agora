"""Feed logic on top of Mastodon (through the social bridge)."""
from __future__ import annotations

import importlib
import logging
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.bridge import get_social_bridge
from agora.core.config import get_settings
from agora.core.embeddings import signature
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.groups import create_group, is_member, post_to_group
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User

from . import ranking
from .models import FeedDiscussion, FeedPost
from .vectors import CONTENT_AUDIENCES, vector_of

log = logging.getLogger(__name__)


def _moderation_api() -> Any | None:
    """The moderation api, or None only when the module is not installed outside production (the explicitly
    supported no-moderation development mode). Any other failure raises: safety checks fail closed (Kimi H5)."""
    try:
        moderation_api = importlib.import_module("agora.modules.moderation.api")
    except ImportError as exc:
        if (isinstance(exc, ModuleNotFoundError) and (exc.name or "").startswith("agora.modules.moderation")
                and not get_settings().is_production):
            return None
        log.warning("safety_check_failed check=moderation_import", exc_info=True)
        raise _safety_unavailable() from exc
    return moderation_api


def _safety_unavailable() -> HTTPException:
    return HTTPException(status_code=503, detail="safety checks are unavailable; try again later")


def _blocked(db: Session, user_id: str) -> set[str]:
    """Everyone `user_id` blocked or is blocked by. Fails the request (503) when that cannot be established."""
    mod = _moderation_api()
    if mod is None:
        return set()
    try:
        return set(mod.blocked_ids(db, user_id))
    except Exception as exc:
        log.warning("safety_check_failed check=blocked_ids", exc_info=True)
        raise _safety_unavailable() from exc


def _is_blocked(db: Session, a: str, b: str) -> bool:
    """True when either blocked the other, and also when that cannot be established (fail closed)."""
    try:
        mod = _moderation_api()
        return bool(mod.is_blocked(db, a, b)) if mod is not None else False
    except Exception:
        log.warning("safety_check_failed check=is_blocked", exc_info=True)
        return True


def _muted(db: Session, user_id: str) -> set[str]:
    try:
        from agora.modules.moderation.api import muted_ids

        return set(muted_ids(db, user_id))
    except Exception:  # noqa: BLE001 - module missing: nothing muted
        return set()


def _muted_words(db: Session, user_id: str) -> tuple[list[str], Any]:
    try:
        from agora.modules.moderation.api import muted_words, text_is_muted

        return list(muted_words(db, user_id)), text_is_muted
    except Exception:  # noqa: BLE001
        return [], None


def _reachable(db: Session, user_id: str) -> bool:
    """moderation.api.is_reachable: the account may be reached at all (active, age check passed). Uncertain = no;
    without the moderation module (development only) the account status decides."""
    try:
        mod = _moderation_api()
        fn = getattr(mod, "is_reachable", None) if mod is not None else None
        if fn is None:
            u = db.get(User, user_id)
            return bool(u is not None and u.status == "active")
        return bool(fn(db, user_id))
    except Exception:
        log.warning("safety_check_failed check=is_reachable", exc_info=True)
        return False


def _teen_ok(db: Session, a: str, b: str) -> bool:
    """Teen/adult pair policy. Uncertain (check failed) means no: never introduce an uncertain pair."""
    try:
        mod = _moderation_api()
        return bool(mod.teen_pair_allowed(db, a, b)) if mod is not None else True
    except Exception:
        log.warning("safety_check_failed check=teen_pair", exc_info=True)
        return False


AUTHOR_PROFILE_FIELDS = ("career_stage", "fields")  # the only profile fields a feed author card may carry


def _display(db: Session, user: User, viewer_id: str | None = None) -> dict[str, Any]:
    """Author card for `viewer_id`: only what that viewer may see of the author's profile (Kimi H4). With no viewer,
    or when visibility cannot be established, only the account name members already see elsewhere."""
    out: dict[str, Any] = {"user_id": user.id, "display_name": user.display_name}
    if not viewer_id:
        return out
    try:
        from agora.modules.profile.api import visible_profile

        p = visible_profile(db, user.id, viewer_id)
    except Exception:
        log.warning("safety_check_failed check=visible_profile", exc_info=True)
        return out
    if p:
        out["display_name"] = p.get("display_name") or user.display_name
        out.update({f: p[f] for f in AUTHOR_PROFILE_FIELDS if f in p})
    return out


def _may_reach_ids(db: Session, viewer_id: str, ids: set[str]) -> set[str]:
    """Those of `ids` that `_reachable` and `_teen_ok` allow (moderation.api.may_reach_ids, one batch)."""
    try:
        fn = getattr(_moderation_api(), "may_reach_ids", None)
        if fn is not None:
            return set(fn(db, viewer_id, ids))
    except Exception:
        log.warning("safety_check_failed check=may_reach_ids", exc_info=True)
        return set()
    return {i for i in ids if _reachable(db, i) and _teen_ok(db, viewer_id, i)}


def user_for_account(db: Session, account_id: str) -> User | None:
    return db.execute(select(User).where(User.mastodon_account_id == account_id)).scalars().first()


def require_account(user: User | None) -> str:
    if user is None or not user.mastodon_account_id:
        raise BadRequest("connect your feed first (Settings > Connect your feed)")
    return user.mastodon_account_id


def enrich(db: Session, statuses: list[dict[str, Any]], viewer_id: str) -> list[dict[str, Any]]:
    """Add the Agora author and the discuss group (if any) to Mastodon statuses; drop blocked and muted authors and
    posts with the viewer's muted words (only for this viewer: nothing is removed for anyone else)."""
    blocked = _blocked(db, viewer_id) | _muted(db, viewer_id)
    words, matches = _muted_words(db, viewer_id)
    accounts = {s.get("account_id") for s in statuses}
    users = {u.mastodon_account_id: u for u in db.execute(
        select(User).where(User.mastodon_account_id.in_(accounts))).scalars().all()} if accounts else {}
    disc = {d.status_id: d.group_id for d in db.execute(select(FeedDiscussion).where(
        FeedDiscussion.status_id.in_([str(s.get("id")) for s in statuses]))).scalars().all()} if statuses else {}
    # One batch for the page (no query per post): who may be shown at all, their author cards, discussion memberships.
    cards = _cards(db, {u.id: u for u in users.values()}, viewer_id)
    member_of = _member_groups(db, viewer_id, set(disc.values()))
    out = []
    for s in statuses:
        u = users.get(s.get("account_id"))
        if u is not None and (u.id in blocked or u.status in ("banned", "deleted") or u.id not in cards):
            continue  # blocked either way, muted, or an author who may not be reached (deactivated, held, ...)
        if words and matches is not None and matches(words, str(s.get("text") or "")):
            continue
        item = dict(s)
        item["author"] = cards[u.id] if u else None
        gid = disc.get(str(s.get("id")))
        # Only members get the group link; others get "Discuss", which joins them first (review #12).
        item["discuss_group_id"] = gid if gid and gid in member_of else None
        out.append(item)
    return out


def _cards(db: Session, users: dict[str, User], viewer_id: str) -> dict[str, dict[str, Any]]:
    """Author cards (`_display`) for many authors at once; authors the viewer may not see are left out. Without the
    profile module, the account names of reachable authors. Fails closed."""
    if not users:
        return {}
    try:
        try:
            from agora.modules.profile.api import visible_cards
        except ImportError:
            visible_cards = None
        if visible_cards is not None:
            return dict(visible_cards(db, set(users), viewer_id, AUTHOR_PROFILE_FIELDS))
        mod = _moderation_api()
        shown = set(mod.reachable_ids(db, set(users))) | ({viewer_id} & set(users)) if mod is not None else set(users)
        return {uid: {"user_id": uid, "display_name": users[uid].display_name} for uid in shown}
    except Exception:
        log.warning("safety_check_failed check=visible_cards", exc_info=True)
        return {}


def _member_groups(db: Session, viewer_id: str, group_ids: set[str]) -> set[str]:
    if not group_ids:
        return set()
    return set(db.scalars(select(GroupMember.group_id).where(
        GroupMember.user_id == viewer_id, GroupMember.group_id.in_(group_ids), GroupMember.left_at.is_(None))))


def home(db: Session, viewer: User, limit: int = 40, max_id: str | None = None) -> list[dict[str, Any]]:
    acct = require_account(viewer)
    return enrich(db, get_social_bridge().home_timeline(acct, limit=limit, max_id=max_id), viewer.id)


def index_status(db: Session, status: dict[str, Any]) -> FeedPost | None:
    sid = str(status.get("status_id") or status.get("id") or "")
    acct = status.get("account_id")
    if not sid or not acct:
        return None
    text = (status.get("text") or "")[:5000]
    row = db.execute(select(FeedPost).where(FeedPost.status_id == sid)).scalar_one_or_none()
    if row is None:
        row = FeedPost(status_id=sid, account_id=str(acct))
        db.add(row)
    u = user_for_account(db, str(acct))
    row.user_id = u.id if u else None
    row.text = text
    row.visibility = status.get("visibility") or "public"
    row.posted_at = ranking.parse_time(status.get("created_at")) or utcnow()
    # Only public and quiet-public text is ever turned into a vector; followers-only and direct posts are not.
    row.embedding = vector_of(text) if row.visibility in CONTENT_AUDIENCES else None
    row.embed_sig = signature()
    db.flush()
    return row


def suggestions(db: Session, viewer: User, limit: int = 5) -> dict[str, Any]:
    people: list[dict[str, Any]] = []
    try:
        from agora.modules.matching.api import search_people
        from agora.modules.profile.api import profile_text

        text = profile_text(db, viewer.id) or ""
        exclude = _blocked(db, viewer.id) | {viewer.id}
        exclude |= _muted(db, viewer.id)
        try:
            hits = search_people(db, text, exclude_user_ids=tuple(exclude), limit=limit, viewer_id=viewer.id,
                                  basis="matching")  # own-profile query; why is visibility-filtered (N4)
        except TypeError:  # an older matching api without viewer_id
            hits = search_people(db, text, exclude_user_ids=tuple(exclude), limit=limit)
        ids = {r["user_id"] for r in hits}
        users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
        ok = _may_reach_ids(db, viewer.id, set(users))
        cards = _cards(db, {i: users[i] for i in ok}, viewer.id)
        people = [{**cards[r["user_id"]], "score": r.get("score"), "why": r.get("why")}
                  for r in hits if r["user_id"] in cards]
    except Exception:  # noqa: BLE001
        people = []
    return {"people": people, "groups": _discussions(db, viewer, limit)}


def _discussions(db: Session, viewer: User, limit: int) -> list[dict[str, Any]]:
    """Open post discussions to join. A discussion's name quotes its post, so it follows the author's "suggest my
    public posts" choice (suggest.unsuggestable); a post that cannot be read any more is not listed."""
    from .suggest import unsuggestable

    blocked = _blocked(db, viewer.id)
    rows = [g for g in db.execute(select(Group).where(Group.kind == "discuss", Group.status == "open")
                                  .order_by(Group.created_at.desc()).limit(50)).scalars().all()
            if g.created_by not in blocked]
    mine = _member_groups(db, viewer.id, {g.id for g in rows})
    rows = [g for g in rows if g.id not in mine]
    sids = {(g.meta or {}).get("status_id") for g in rows} - {None}
    known = {p.status_id: p.account_id for p in db.execute(
        select(FeedPost).where(FeedPost.status_id.in_(sids))).scalars().all()} if sids else {}
    authors = {str(a) for g in rows if (a := (g.meta or {}).get("author_account_id")
                                         or known.get((g.meta or {}).get("status_id")))}
    never = unsuggestable(db, viewer, authors)  # one answer for every author known here
    out: list[dict[str, Any]] = []
    for g in rows:
        if len(out) >= limit:
            break
        sid = (g.meta or {}).get("status_id")
        if sid:
            account = (g.meta or {}).get("author_account_id") or known.get(sid)
            if not account:
                try:
                    status = get_social_bridge().get_status(sid, as_account=viewer.mastodon_account_id)
                except Exception as exc:  # noqa: BLE001 - one unreadable post must not cost the other suggestions
                    log.warning("discussion skipped, post unreadable: %s", type(exc).__name__)
                    continue
                account = str(status.get("account_id") or "") if status else ""
            if not account or account in never or (account not in authors and unsuggestable(db, viewer, {account})):
                continue
        out.append({"group_id": g.id, "name": g.name, "status_id": sid})
    return out


def follow(db: Session, viewer: User, target_id: str, on: bool = True) -> None:
    acct = require_account(viewer)
    target = db.get(User, target_id)
    if target is None or not target.mastodon_account_id or target.id == viewer.id:
        raise NotFound("user not found")
    if _is_blocked(db, viewer.id, target.id):
        raise Forbidden("not allowed")
    if on and not (_reachable(db, target.id) and _teen_ok(db, viewer.id, target.id)):
        # Third-pass N8: the teen rule (share a group or be connected) applies to follows as to every other contact
        # path. Same neutral answer as a block. Unfollowing is always allowed.
        raise Forbidden("not allowed")
    bridge = get_social_bridge()
    if on:
        bridge.follow(acct, target.mastodon_account_id)
        events.publish(db, "feed.followed", {"follower_id": viewer.id, "followee_id": target.id})
    else:
        bridge.unfollow(acct, target.mastodon_account_id)


def discuss(db: Session, viewer: User, status_id: str) -> dict[str, Any]:
    status = get_social_bridge().get_status(status_id, as_account=viewer.mastodon_account_id)
    if status is None or status.get("visibility", "public") != "public":
        raise NotFound("post not found")
    author = user_for_account(db, str(status.get("account_id")))
    if author is not None and _is_blocked(db, viewer.id, author.id):
        raise NotFound("post not found")
    d = db.execute(select(FeedDiscussion).where(FeedDiscussion.status_id == status_id)).scalar_one_or_none()
    created = False
    if d is None:
        snippet = " ".join((status.get("text") or "").split())[:60]
        group = create_group(db, f"Discuss: {snippet}" if snippet else "Discuss a post", viewer.id,
                             description="Group discussion of a feed post", kind="discuss",
                             meta={"status_id": status_id, "author_account_id": str(status.get("account_id") or "")})
        d = FeedDiscussion(status_id=status_id, group_id=group.id, created_by=viewer.id)
        db.add(d)
        db.flush()
        post_to_group(db, group.id, f"Discussing this post: {status.get('url') or status_id}", topic="post")
        created = True
    elif not is_member(db, d.group_id, viewer.id):
        from agora.modules.groups import api as gapi

        gapi.admit(db, d.group_id, viewer.id, via="system", by_user_id=d.created_by, chosen=False, self_join=True)
    return {"group_id": d.group_id, "status_id": status_id, "created": created}


def create_post(db: Session, viewer: User, text: str, visibility: str = "public") -> dict[str, Any]:
    """A member's own post, written in Agora and posted to their linked feed with their own token (LIVE-053)."""
    text = (text or "").strip()
    if not text or len(text) > 500:
        raise BadRequest("a post must be 1-500 characters")
    if visibility not in ("public", "unlisted", "private"):
        raise BadRequest("bad visibility")
    _check_post_text(text)
    text = _safe_mentions(db, viewer, text)
    from agora.core.bridge import post_status_and_publish

    sid = post_status_and_publish(db, viewer.id, require_account(viewer), text, visibility)
    events.publish(db, "feed.posted", {"user_id": viewer.id, "status_id": sid})
    return {"status_id": sid}


def _safe_mentions(db: Session, viewer: User, text: str) -> str:
    """Review safety #1: no @mention reaches a younger member the author may not contact (mentions.py)."""
    from .mentions import guard_mentions

    return guard_mentions(db, viewer, text, lambda a, b: _reachable(db, b) and _teen_ok(db, a, b)
                          and not _is_blocked(db, a, b))


def _check_post_text(text: str) -> None:
    try:
        from agora.modules.moderation.api import check_text
    except ImportError:
        return
    ok, reasons = check_text(text)
    if not ok:
        raise BadRequest("text not allowed: " + ", ".join(reasons))


def share_summary(db: Session, viewer: User, group_id: str, text: str, visibility: str = "public") -> dict[str, Any]:
    if not is_member(db, group_id, viewer.id):
        raise Forbidden("not a member of this group")
    text = (text or "").strip()
    if not text or len(text) > 2000:
        raise BadRequest("summary must be 1-2000 characters")
    if visibility not in ("public", "unlisted"):
        raise BadRequest("bad visibility")
    try:
        from agora.modules.moderation.api import check_text

        ok, reasons = check_text(text)
        if not ok:
            raise BadRequest("text not allowed: " + ", ".join(reasons))
    except ImportError:
        pass
    text = _safe_mentions(db, viewer, text)
    from agora.core.bridge import post_status_and_publish

    sid = post_status_and_publish(db, viewer.id, require_account(viewer), text, visibility)
    events.publish(db, "feed.summary_shared", {"group_id": group_id, "user_id": viewer.id, "status_id": sid})
    return {"status_id": sid}
