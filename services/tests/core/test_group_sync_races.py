"""A join or leave that commits while a full sync of the group's chat channel is pending or running reaches the
engine: membership changes queue their per-user add/remove once the channel exists (read fresh, not from a stale
session), and the full sync reads membership right before its engine calls, so it never undoes a newer change."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm.attributes import set_committed_value

from agora.core import sideeffects
from agora.core.groups import (
    CHAT_ADD,
    CHAT_GROUP_SYNC,
    CHAT_REMOVE,
    _enqueue_group_sync,
    _group_sync,
    add_member,
    chat_sync_key,
    create_group,
    remove_member,
)
from agora.core.ids import utcnow
from agora.core.models import GroupMember
from agora.core.sideeffects import SideEffect


def _members(chat, group) -> list[str]:
    return chat.channels[group.zulip_channel_id]["members"]


def _group_with_channel(db, make_user):
    ann = make_user("Ann")
    g = create_group(db, "G", ann.id)
    sideeffects.drain(db)
    db.commit()
    db.refresh(g)
    assert g.zulip_channel_id
    return ann, g


def _per_user_rows(db, g, u) -> list[str]:
    return [r.kind for r in db.scalars(select(SideEffect).where(SideEffect.key == chat_sync_key(g.id, u.id)))]


def test_join_while_a_sync_is_pending_queues_its_own_add(db, make_user, chat):
    _ann, g = _group_with_channel(db, make_user)
    bo = make_user("Bo")
    _enqueue_group_sync(db, g.id)  # a full sync is pending (or claimed by a worker that already read membership)
    db.flush()
    set_committed_value(g, "zulip_channel_id", None)  # this session read the group before the channel was saved
    add_member(db, g.id, bo.id)
    assert _per_user_rows(db, g, bo) == [CHAT_ADD]
    db.commit()
    sideeffects.drain(db)
    db.commit()
    assert bo.zulip_user_id in _members(chat, g)


def test_leave_while_a_sync_is_pending_queues_its_own_remove(db, make_user, chat):
    _ann, g = _group_with_channel(db, make_user)
    bo = make_user("Bo")
    add_member(db, g.id, bo.id)
    db.commit()
    sideeffects.drain(db)
    db.commit()
    assert bo.zulip_user_id in _members(chat, g)
    _enqueue_group_sync(db, g.id)
    db.flush()
    set_committed_value(g, "zulip_channel_id", None)
    remove_member(db, g.id, bo.id)
    assert CHAT_REMOVE in _per_user_rows(db, g, bo)
    db.commit()
    sideeffects.drain(db)
    db.commit()
    assert bo.zulip_user_id not in _members(chat, g)


def test_a_rejoin_during_a_running_sync_is_not_undone(db, make_user, chat, monkeypatch):
    """The sync lists the engine; meanwhile Bo rejoins and his own add runs. The sync must not remove him."""
    _ann, g = _group_with_channel(db, make_user)
    bo = make_user("Bo")
    add_member(db, g.id, bo.id)
    db.commit()
    sideeffects.drain(db)
    m = db.scalars(select(GroupMember).where(GroupMember.user_id == bo.id)).one()
    m.left_at = utcnow()  # Bo left; his remove has not reached the engine yet
    db.commit()
    real = chat.list_channel_members

    def listing(cid):
        seen = real(cid)
        db.add(GroupMember(group_id=g.id, user_id=bo.id, role="member"))  # Bo rejoins while the sync runs
        db.flush()
        return seen

    monkeypatch.setattr(chat, "list_channel_members", listing)
    _group_sync(db, {"group_id": g.id})
    assert bo.zulip_user_id in _members(chat, g)


def test_a_leave_during_a_running_sync_is_not_undone(db, make_user, chat, monkeypatch):
    """The sync lists the engine (Bo is not in it yet); meanwhile Bo leaves. The sync must not add him."""
    _ann, g = _group_with_channel(db, make_user)
    bo = make_user("Bo")
    db.add(GroupMember(group_id=g.id, user_id=bo.id, role="member"))  # joined; his add has not run yet
    db.commit()
    real = chat.list_channel_members

    def listing(cid):
        seen = real(cid)
        db.scalars(select(GroupMember).where(GroupMember.user_id == bo.id)).one().left_at = utcnow()
        db.flush()
        return seen

    monkeypatch.setattr(chat, "list_channel_members", listing)
    _group_sync(db, {"group_id": g.id})
    assert bo.zulip_user_id not in _members(chat, g)


def test_sync_rows_still_run_through_the_outbox(db, make_user, chat):
    _ann, g = _group_with_channel(db, make_user)
    bo = make_user("Bo")
    db.add(GroupMember(group_id=g.id, user_id=bo.id, role="member"))
    db.flush()
    _enqueue_group_sync(db, g.id)
    db.commit()
    sideeffects.drain(db)
    db.commit()
    assert bo.zulip_user_id in _members(chat, g)
    assert db.scalars(select(SideEffect.status).where(SideEffect.kind == CHAT_GROUP_SYNC)).all()
