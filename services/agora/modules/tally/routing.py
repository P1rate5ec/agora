"""Which groups a question goes to: cached group vectors, the rules about who is never asked, quiet notifications.

Runs in the worker, not in the asker's request: how long asking takes says nothing about how many groups matched.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import datetime

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from agora.core.config import get_settings
from agora.core.db import nearest
from agora.core.embeddings import embed_one, get_embedder
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User
from agora.core.notify import notify

from . import rules
from .models import TallyDelivery, TallyGroupIndex, TallyGroupSettings, TallyQuestion

INDEX_BATCH = 200


# ---- the index ---------------------------------------------------------------------------------------------------
def _model_key() -> str:
    s = get_settings()
    return f"{s.embedding_model or 'hashing'}:{get_embedder().dim}"[:128]


def group_text(group: Group, s: TallyGroupSettings | None) -> str:
    topics = list(s.topics or []) if s else []
    if s and s.topics_only:
        return " ".join(map(str, topics)).strip()
    own = list((group.meta or {}).get("topics", []) or [])
    return " ".join([group.name, group.description or "", *map(str, own), *map(str, topics)]).strip()


def index_groups(db: Session, groups: list[Group]) -> int:
    """Bring the cached vectors of these groups up to date. Only changed text is embedded. Returns how many were."""
    if not groups:
        return 0
    ids, model = [g.id for g in groups], _model_key()
    rows = {r.group_id: r for r in db.execute(select(TallyGroupIndex).where(TallyGroupIndex.group_id.in_(ids))).scalars()}
    sets = {s.group_id: s for s in db.execute(select(TallyGroupSettings).where(TallyGroupSettings.group_id.in_(ids))).scalars()}
    todo: list[tuple[TallyGroupIndex, str]] = []
    for g in groups:
        text = group_text(g, sets.get(g.id))
        digest = hashlib.sha256(text.encode()).hexdigest()
        row = rows.get(g.id)
        if row is None:
            row = TallyGroupIndex(group_id=g.id, model="", text_hash="", source_at=g.updated_at)
            db.add(row)
        row.source_at = g.updated_at
        if row.model != model or row.text_hash != digest:
            row.model, row.text_hash = model, digest
            todo.append((row, text))
    texts = [t for _, t in todo if t]
    vectors = iter(get_embedder().embed(texts) if texts else [])
    for row, text in todo:
        row.vector = next(vectors) if text else None
    db.flush()
    return len(todo)


def reindex_stale(db: Session, limit: int = INDEX_BATCH) -> int:
    """New groups, changed groups and groups embedded with another model, a bounded number at a time."""
    rows = db.execute(select(Group).outerjoin(TallyGroupIndex, TallyGroupIndex.group_id == Group.id)
                      .where(Group.status == "open", Group.kind.in_(rules.askable_kinds()),
                             or_(TallyGroupIndex.id.is_(None), TallyGroupIndex.source_at < Group.updated_at,
                                 TallyGroupIndex.model != _model_key()))
                      .order_by(Group.updated_at).limit(limit)).scalars().all()
    index_groups(db, list(rows))
    return len(rows)


# ---- who is asked ------------------------------------------------------------------------------------------------
def _floor() -> float:
    base = float(getattr(get_embedder(), "similarity_floor", 0.0) or 0.0)
    return base + (1.0 - base) * rules.MIN_SIMILARITY


def route_groups(db: Session, q: TallyQuestion) -> dict[str, list[str]]:
    """{group id: its human members} for the groups to ask, closest first.

    Never asked: groups that opted out, are closed, are younger than a week or already have a full inbox; any group
    the asker made, is in or was ever in; a group where someone blocked the asker or was blocked by them; and, for the
    rule about younger members, a group that mixes younger and adult people with respect to the asker."""
    from agora.modules.moderation import api as moderation

    waiting = (select(TallyDelivery.group_id).where(TallyDelivery.status == "pending").group_by(TallyDelivery.group_id)
               .having(func.count() >= rules.MAX_WAITING))
    allowed = select(Group.id).where(
        Group.status == "open", Group.kind.in_(rules.askable_kinds()), Group.created_by != q.asker_id,
        Group.created_at <= rules.aware(q.created_at) - rules.min_group_age(),
        ~exists().where(TallyGroupSettings.group_id == Group.id, TallyGroupSettings.opted_out.is_(True)),
        ~exists().where(GroupMember.group_id == Group.id, GroupMember.user_id == q.asker_id),
        Group.id.not_in(waiting))
    hits = nearest(db, TallyGroupIndex, TallyGroupIndex.vector, embed_one(" ".join([q.text, *(q.tags or [])])),
                   k=rules.CANDIDATES, where=[TallyGroupIndex.model == _model_key(), TallyGroupIndex.group_id.in_(allowed)])
    floor = _floor()
    close = [row.group_id for row, sim in hits if sim >= floor]
    members = _humans(db, close)
    everyone = {uid for ids in members.values() for uid in ids}
    blocked = moderation.blocked_ids(db, q.asker_id)
    minors = moderation.minor_ids(db, everyone | {q.asker_id})
    asker_minor = q.asker_id in minors
    out: dict[str, list[str]] = {}
    for gid in close:
        people = members.get(gid, [])
        if not people or blocked & set(people) or any((uid in minors) != asker_minor for uid in people):
            continue
        out[gid] = people
        if len(out) >= rules.MAX_GROUPS:
            break
    return out


def _humans(db: Session, group_ids: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    if group_ids:
        for gid, uid in db.execute(
                select(GroupMember.group_id, GroupMember.user_id).join(User, User.id == GroupMember.user_id)
                .where(GroupMember.group_id.in_(group_ids), GroupMember.left_at.is_(None), User.is_agent.is_(False),
                       User.status == "active")):
            out[gid].append(uid)
    return out


def route(db: Session, question_id: str, now: datetime | None = None) -> None:
    """Send one question out, once. A question closed or withdrawn meanwhile goes nowhere."""
    q = rules.lock_question(db, question_id)
    if q is None or q.status != "open" or q.routed_at is not None:
        return
    chosen = route_groups(db, q)
    for gid in chosen:
        db.add(TallyDelivery(question_id=q.id, group_id=gid, status="pending"))
    q.routed_at = now or utcnow()
    db.flush()
    _tell_admins(db, list(chosen))


def _tell_admins(db: Session, group_ids: list[str]) -> None:
    """Only the groups' admins, and each person at most once a day over all their groups: the inbox itself is there
    for every member."""
    from agora.modules.moderation import api as moderation

    if not group_ids:
        return
    seen: set[str] = set()
    for gid, uid in db.execute(
            select(GroupMember.group_id, GroupMember.user_id).join(User, User.id == GroupMember.user_id)
            .where(GroupMember.group_id.in_(group_ids), GroupMember.left_at.is_(None), GroupMember.role == "admin",
                   User.is_agent.is_(False), User.status == "active").order_by(GroupMember.joined_at)):
        if uid in seen:
            continue
        seen.add(uid)
        if moderation.allow_action(db, uid, "tally.question_notice", 1, rules.DAY):
            notify(db, uid, "tally.question", "Has anyone in your group tried this?",
                   "An anonymous question is waiting in your group's private inbox.",
                   {"group_id": gid, "link": f"/has-anyone-tried?view=answer&group={gid}"})
