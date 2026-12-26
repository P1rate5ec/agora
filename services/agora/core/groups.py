"""Group helpers shared by every module. HTTP routes for groups live in agora.modules.groups."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import events, release_resume, sideeffects
from .bridge import get_chat_bridge
from .errors import Forbidden, NotFound
from .ids import utcnow
from .models import Group, GroupMember, User


def _zulip_ids(db: Session, user_ids: list[str]) -> list[str]:
    rows = db.execute(select(User.zulip_user_id).where(User.id.in_(user_ids))).scalars().all()
    return [z for z in rows if z]


def create_group(
    db: Session, name: str, creator_id: str, member_ids: list[str] | None = None, description: str = "",
    kind: str = "study", ai_policy: str = "humans_only", meta: dict | None = None,
) -> Group:
    """The group's chat channel is created AFTER this transaction commits (Kimi M5), by the side effect CHAT_CREATE:
    a rolled-back create leaves no engine channel, and a crash leaves the row queued for the worker to retry. Until
    it runs `zulip_channel_id` is None ("channel pending"); `post_to_group` queues messages behind it."""
    members = list(dict.fromkeys([creator_id, *(member_ids or [])]))
    group = Group(name=name, description=description, zulip_channel_id=None, created_by=creator_id,
                  kind=kind, ai_policy=ai_policy, meta=meta or {})
    db.add(group)
    db.flush()
    for uid in members:
        db.add(GroupMember(group_id=group.id, user_id=uid, role="admin" if uid == creator_id else "member"))
    db.flush()
    sideeffects.enqueue(db, CHAT_CREATE, {"group_id": group.id}, key=channel_key(group.id))
    events.publish(db, "group.created", {"group_id": group.id, "member_ids": members, "kind": kind})
    return group


# ---- the group's chat channel, after commit (Kimi M5) ---------------------------------------------------------
CHAT_CREATE = "chat.create_group_channel"
CHAT_POST = "chat.post_to_new_group"


def channel_key(group_id: str) -> str:
    return f"chat.group_channel:{group_id}"


def _channel_idem_key(group_id: str) -> str:
    """8 hex of an HMAC of the group id with the server secret: the engine channel's name suffix, so a retry finds
    the channel an earlier attempt made, and nobody can guess the name to pre-create it."""
    import hashlib
    import hmac

    from .config import get_settings

    s = get_settings()
    secret = hashlib.sha256(b"agora.groups.channel:" + (s.secrets_key or s.internal_webhook_secret).encode()).digest()
    return hmac.new(secret, group_id.encode(), hashlib.sha256).hexdigest()[:8]


def channel_pending(db: Session, group_id: str) -> bool:
    """True while the group's channel is queued (or dead-lettered) and not yet made."""
    return db.scalar(select(sideeffects.SideEffect.id).where(
        sideeffects.SideEffect.key == channel_key(group_id),
        sideeffects.SideEffect.status.in_(("pending", "dead")))) is not None


def ensure_group_channel(db: Session, group_id: str) -> str | None:
    """Create the group's chat channel if it has none; idempotent (safe to run twice or after a crash). Members are
    taken from Agora's membership when it RUNS, so joins and leaves before it ran are reflected. Engine errors
    propagate (the side-effect runner retries with backoff). Only call it from a side effect, never in a request."""
    q = select(Group).where(Group.id == group_id)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()  # the after-commit run and a worker run never both create
    group = db.scalars(q).first()
    if group is None:  # deleted since (a rolled-back create leaves no row and no side effect)
        return None
    if group.zulip_channel_id:
        return group.zulip_channel_id
    chat = get_chat_bridge()
    zulip_ids = _zulip_ids(db, member_ids(db, group_id))
    ensure = getattr(chat, "ensure_private_channel", None)
    if ensure is not None:
        cid = ensure(group.name, zulip_ids, group.description, idem_key=_channel_idem_key(group_id))
    else:  # a bridge without idempotent create: the DB update right after narrows the double-create window
        cid = chat.create_private_channel(group.name, zulip_ids, group.description)
    group.zulip_channel_id = str(cid)
    db.flush()
    # The engine channel may come from an earlier attempt (members as of then), and members may have joined or left
    # while the create was pending or running: a full sync after this commit makes the channel match Agora.
    _enqueue_group_sync(db, group_id)
    events.publish(db, "group.channel_ready", {"group_id": group_id, "channel_id": group.zulip_channel_id})
    return group.zulip_channel_id


@sideeffects.handler(CHAT_CREATE)
def _chat_create(db: Session, payload: dict) -> None:
    ensure_group_channel(db, payload["group_id"])


@sideeffects.handler(CHAT_POST, scrub=True)  # the payload carries the message text
def _chat_post(db: Session, payload: dict) -> None:
    channel_id = ensure_group_channel(db, payload["group_id"])
    if channel_id:
        get_chat_bridge().send_channel_message(channel_id, payload.get("topic") or "general", payload["content"],
                                               as_bot=payload.get("as_bot"))


def get_group(db: Session, group_id: str) -> Group:
    group = db.get(Group, group_id)
    if group is None:
        raise NotFound("group not found")
    return group


def membership(db: Session, group_id: str, user_id: str) -> GroupMember | None:
    return db.execute(
        select(GroupMember).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id, GroupMember.left_at.is_(None))
    ).scalar_one_or_none()


def is_member(db: Session, group_id: str, user_id: str) -> bool:
    return membership(db, group_id, user_id) is not None


def require_member(db: Session, group_id: str, user_id: str) -> GroupMember:
    m = membership(db, group_id, user_id)
    if m is None:
        raise Forbidden("not a member of this group")
    return m


def require_group_admin(db: Session, group_id: str, user_id: str) -> GroupMember:
    m = require_member(db, group_id, user_id)
    if m.role != "admin":
        raise Forbidden("group admins only")
    return m


def member_ids(db: Session, group_id: str, humans_only: bool = False) -> list[str]:
    stmt = select(GroupMember.user_id).where(GroupMember.group_id == group_id, GroupMember.left_at.is_(None))
    ids = list(db.execute(stmt).scalars().all())
    if humans_only and ids:
        agents = set(db.execute(select(User.id).where(User.id.in_(ids), User.is_agent.is_(True))).scalars().all())
        ids = [i for i in ids if i not in agents]
    return ids


def groups_of(db: Session, user_id: str) -> list[Group]:
    stmt = (select(Group).join(GroupMember, GroupMember.group_id == Group.id)
            .where(GroupMember.user_id == user_id, GroupMember.left_at.is_(None)))
    return list(db.execute(stmt).scalars().all())


def add_member(db: Session, group_id: str, user_id: str, role: str = "member") -> GroupMember:
    """Idempotent: a member who is already in (or joins concurrently) gets the existing row back. The partial unique
    index `uq_group_members_active` allows one active row per (group, user); the loser of a race catches the
    IntegrityError inside a SAVEPOINT and returns the winner's row (audit M1). The chat channel change runs after
    commit through the side-effect outbox (audit H2), so a rolled-back join never adds anyone to the channel."""
    group = _group_for_change(db, group_id)
    existing = membership(db, group_id, user_id)
    if existing:
        return existing
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("user not found")
    if user.is_agent and group.ai_policy == "humans_only":
        raise Forbidden("this group is humans-only")
    m = GroupMember(group_id=group_id, user_id=user_id, role=role)
    try:
        with db.begin_nested():
            db.add(m)
            db.flush()
    except IntegrityError:
        existing = membership(db, group_id, user_id)
        if existing is None:
            raise
        return existing
    if group.zulip_channel_id and user.zulip_user_id:
        _enqueue_chat_sync(db, CHAT_ADD, group, user)
    elif not group.zulip_channel_id and channel_pending(db, group_id):
        _enqueue_group_sync(db, group_id)  # runs once the channel exists (see _group_sync)
    events.publish(db, "group.member_joined", {"group_id": group_id, "user_id": user_id})
    return m


def _group_for_change(db: Session, group_id: str) -> Group:
    """The group, for a join or leave. On Postgres a FOR SHARE lock waits for a running channel create or full sync
    (they hold FOR UPDATE), so the change commits either before they read membership or after they are done. The
    channel id is read fresh: once it exists the per-user add/remove is queued, whatever else is pending."""
    group = get_group(db, group_id)
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(Group.id).where(Group.id == group_id).with_for_update(read=True))
    if group.zulip_channel_id is None and group not in db.new:
        db.refresh(group, ["zulip_channel_id"])  # set after commit by another session (the side-effect runner)
    return group


def remove_member(db: Session, group_id: str, user_id: str) -> None:
    group = _group_for_change(db, group_id)
    m = membership(db, group_id, user_id)
    if m is None:
        return
    m.left_at = utcnow()
    user = db.get(User, user_id)
    if group.zulip_channel_id and user and user.zulip_user_id:
        _enqueue_chat_sync(db, CHAT_REMOVE, group, user)
    elif not group.zulip_channel_id and channel_pending(db, group_id):
        _enqueue_group_sync(db, group_id)
    events.publish(db, "group.member_left", {"group_id": group_id, "user_id": user_id})


# Chat channel membership changes run after commit (agora.core.sideeffects). The kind records the intent at enqueue
# time (chat.status reads pending/dead adds), but the handler decides add vs remove from Agora's membership WHEN IT
# RUNS (like reconcile.sync_group_channel): a delayed add retried after a successful leave removes instead of putting
# the ex-member back (review finding 2). One open row per (group, user) key: a newer intent supersedes older pending
# or dead rows, so the newest intent is the one that runs next. Both engine calls are idempotent.
CHAT_ADD = "chat.add_channel_members"
CHAT_REMOVE = "chat.remove_channel_members"


def chat_sync_key(group_id: str, user_id: str) -> str:
    return f"chat.member:{group_id}:{user_id}"


def _enqueue_chat_sync(db: Session, kind: str, group: Group, user: User) -> None:
    from sqlalchemy import update

    key = chat_sync_key(group.id, user.id)
    db.flush()
    db.execute(update(sideeffects.SideEffect)
               .where(sideeffects.SideEffect.key == key, sideeffects.SideEffect.status.in_(("pending", "dead")))
               .values(status="done", done_at=utcnow(), last_error="superseded")
               .execution_options(synchronize_session="fetch"))
    sideeffects.enqueue(db, kind, {"group_id": group.id, "user_id": user.id, "channel_id": group.zulip_channel_id,
                                   "zulip_user_ids": [user.zulip_user_id]}, key=key)


def _chat_sync(db: Session, kind: str, payload: dict) -> None:
    group_id, user_id = payload.get("group_id"), payload.get("user_id")
    chat = get_chat_bridge()
    if not group_id or not user_id:  # rows queued before review finding 2: no membership to check, run as queued
        fn = chat.add_channel_members if kind == CHAT_ADD else chat.remove_channel_members
        fn(payload["channel_id"], list(payload["zulip_user_ids"]))
        return
    group = db.get(Group, group_id)
    channel_id = (group.zulip_channel_id if group else None) or payload.get("channel_id")
    user = db.get(User, user_id)
    zulip_ids = [user.zulip_user_id] if user is not None and user.zulip_user_id else list(payload.get("zulip_user_ids") or [])
    if not channel_id or not zulip_ids:
        return
    if group is not None and membership(db, group_id, user_id) is not None:
        chat.add_channel_members(channel_id, zulip_ids)
    else:
        chat.remove_channel_members(channel_id, zulip_ids)


@sideeffects.handler(CHAT_ADD)
def _chat_add(db: Session, payload: dict) -> None:
    _chat_sync(db, CHAT_ADD, payload)


@sideeffects.handler(CHAT_REMOVE)
def _chat_remove(db: Session, payload: dict) -> None:
    _chat_sync(db, CHAT_REMOVE, payload)


# Full channel membership sync of one group (add every current member, remove everyone who left), queued after the
# channel id is saved and by joins and leaves while the channel is pending. It reads membership when it RUNS; with no
# channel yet it does nothing, because the sync queued by the create runs after that commit and reads it then.
CHAT_GROUP_SYNC = "chat.sync_group_channel"


def group_sync_key(group_id: str) -> str:
    return f"chat.group_sync:{group_id}"


def _enqueue_group_sync(db: Session, group_id: str) -> None:
    sideeffects.enqueue(db, CHAT_GROUP_SYNC, {"group_id": group_id}, key=group_sync_key(group_id))


@sideeffects.handler(CHAT_GROUP_SYNC)
def _group_sync(db: Session, payload: dict) -> None:
    """Holds the group row lock (Postgres) while it runs, so joins and leaves (FOR SHARE in `_group_for_change`)
    commit before it or after it; membership is read right before the engine calls, after the engine listing."""
    q = select(Group).where(Group.id == payload.get("group_id")).execution_options(populate_existing=True)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()
    group = db.scalars(q).first()
    if group is None or not group.zulip_channel_id:
        return
    chat = get_chat_bridge()
    lister = getattr(chat, "list_channel_members", None)  # optional: call the engine only for real differences
    engine = {str(z) for z in (lister(group.zulip_channel_id) or [])} if lister is not None else None
    rows = db.execute(select(GroupMember.user_id, GroupMember.left_at).where(GroupMember.group_id == group.id)
                      .execution_options(populate_existing=True)).all()
    active = {uid for uid, left in rows if left is None}
    gone = {uid for uid, left in rows if left is not None} - active
    add, remove = _zulip_ids(db, sorted(active)), _zulip_ids(db, sorted(gone))
    if engine is not None:
        add, remove = [z for z in add if str(z) not in engine], [z for z in remove if str(z) in engine]
    if add:
        chat.add_channel_members(group.zulip_channel_id, add)
    if remove:
        chat.remove_channel_members(group.zulip_channel_id, remove)


def post_to_group(db: Session, group_id: str, content: str, topic: str = "general", as_bot: str | None = None) -> str | None:
    """Post now when the group has a channel. While its channel is pending (a group created in this transaction, or
    one whose create is still retrying) the message is queued after the channel and None is returned. Nothing is said by
    a job of a feature that was just switched on after a pause (release_resume): its news is in the in-app list."""
    group = get_group(db, group_id)
    if release_resume.is_quiet(db):
        return None
    if not group.zulip_channel_id:
        db.refresh(group, ["zulip_channel_id"])  # the after-commit create may have set it from another session
    if not group.zulip_channel_id:
        if channel_pending(db, group_id):
            sideeffects.enqueue(db, CHAT_POST, {"group_id": group_id, "topic": topic, "content": content,
                                                "as_bot": as_bot})
        return None
    return get_chat_bridge().send_channel_message(group.zulip_channel_id, topic, content, as_bot=as_bot)


def erase_user(db: Session, user_id: str) -> int:
    """Account deletion: leave every group (and its Zulip channel), drop the membership rows, and hand
    `created_by` of groups they created to the longest-standing remaining admin (or member). Returns groups touched."""
    from sqlalchemy import delete as sa_delete

    rows = db.execute(select(GroupMember).where(GroupMember.user_id == user_id)).scalars().all()
    for m in rows:
        if m.left_at is None:
            remove_member(db, m.group_id, user_id)
    db.execute(sa_delete(GroupMember).where(GroupMember.user_id == user_id))
    owned = db.execute(select(Group).where(Group.created_by == user_id)).scalars().all()
    for g in owned:
        heirs = db.execute(select(GroupMember).where(GroupMember.group_id == g.id, GroupMember.left_at.is_(None))
                           .order_by(GroupMember.role != "admin", GroupMember.joined_at)).scalars().all()
        g.created_by = heirs[0].user_id if heirs else ""
        if heirs and heirs[0].role != "admin":
            heirs[0].role = "admin"
    db.flush()
    return len(rows)
