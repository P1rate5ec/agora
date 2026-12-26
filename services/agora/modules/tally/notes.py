"""A group's private notes ("what we tried") and its settings for this feature."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.embeddings import embed_one
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.models import Group, User

from . import routing, rules
from .models import TallyDelivery, TallyGroupSettings, TallyNote


# ---- settings ----------------------------------------------------------------------------------------------------
def _settings_out(group: Group, s: TallyGroupSettings | None, admin: bool) -> dict[str, Any]:
    return {"group_id": group.id, "opted_out": bool(s and s.opted_out), "topics": list(s.topics or []) if s else [],
            "topics_only": bool(s and s.topics_only), "can_edit": admin, "ai_reads": group.ai_policy != "humans_only"}


def get_settings(db: Session, group_id: str, user_id: str) -> dict[str, Any]:
    group = rules.require_reader(db, group_id, user_id)
    return _settings_out(group, rules.settings_row(db, group_id),
                         core_groups.require_member(db, group_id, user_id).role == "admin")


def set_settings(db: Session, group_id: str, user_id: str, opted_out: bool | None, topics: list[str] | None,
                 topics_only: bool | None = None) -> dict[str, Any]:
    core_groups.require_group_admin(db, group_id, user_id)
    group = core_groups.get_group(db, group_id)
    if group.status != "open":
        raise Conflict("this group is closed")
    # Locks the group row: two admins saving at once never make two settings rows.
    db.execute(select(Group.id).where(Group.id == group_id).with_for_update())
    s = rules.settings_row(db, group_id)
    if s is None:
        s = TallyGroupSettings(group_id=group_id, opted_out=False, topics=[], topics_only=False)
        db.add(s)
    if opted_out is not None:
        s.opted_out = opted_out
    if topics is not None:
        s.topics = list(dict.fromkeys(t.strip()[:100] for t in topics if t.strip()))[:30]
    if topics_only is not None:
        s.topics_only = topics_only
    db.flush()
    if s.opted_out:
        drop_undecided(db, group_id)
    routing.index_groups(db, [group])
    return _settings_out(group, s, True)


def drop_undecided(db: Session, group_id: str) -> None:
    db.execute(delete(TallyDelivery).where(TallyDelivery.group_id == group_id, TallyDelivery.status.in_(rules.UNDECIDED)))
    db.flush()


# ---- notes -------------------------------------------------------------------------------------------------------
def _note_out(n: TallyNote, user_id: str, admin: bool, name: str | None) -> dict[str, Any]:
    mine = n.created_by == user_id
    return {"id": n.id, "group_id": n.group_id, "text": n.text, "created_by": n.created_by,
            "author_name": name, "ai_ok": n.ai_ok, "mine": mine, "can_edit": mine, "can_delete": mine or admin,
            "created_at": rules.aware(n.created_at).isoformat(), "updated_at": rules.aware(n.updated_at).isoformat()}


def _clean(text: str) -> str:
    text = text.strip()
    if not text:
        raise BadRequest("write something first")
    return text


def add_note(db: Session, group_id: str, user_id: str, text: str, ai_ok: bool | None = None) -> dict[str, Any]:
    """`ai_ok`: may the group's AI read this note? Left out: only if the group lets AI read at this moment."""
    group = rules.require_reader(db, group_id, user_id)
    if rules.is_agent(db, user_id) and group.ai_policy != "post":
        raise Forbidden("this group does not let AI write")
    if group.status != "open":
        raise Conflict("this group is closed")
    text = _clean(text)
    if db.execute(select(func.count()).select_from(TallyNote).where(TallyNote.group_id == group_id)).scalar_one() >= rules.MAX_NOTES:
        raise Conflict(f"a group can keep {rules.MAX_NOTES} notes; delete some first")
    n = TallyNote(group_id=group_id, created_by=user_id, text=text, vector=embed_one(text),
                  ai_ok=group.ai_policy != "humans_only" if ai_ok is None else ai_ok)
    db.add(n)
    db.flush()
    admin = core_groups.require_member(db, group_id, user_id).role == "admin"
    return _note_out(n, user_id, admin, _names(db, group_id, {user_id}).get(user_id))


def _names(db: Session, group_id: str, ids: set[str]) -> dict[str, str]:
    """Names of people who are in the group now; someone who left is not named."""
    here = ids & set(core_groups.member_ids(db, group_id))
    return {i: n for i, n in db.execute(select(User.id, User.display_name).where(User.id.in_(here)))} if here else {}


def list_notes(db: Session, group_id: str, user_id: str, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    """Newest first. An AI member sees only the notes AI may read."""
    rules.require_reader(db, group_id, user_id)
    admin = core_groups.require_member(db, group_id, user_id).role == "admin"
    where = [TallyNote.group_id == group_id] + ([TallyNote.ai_ok.is_(True)] if rules.is_agent(db, user_id) else [])
    rows = list(db.execute(select(TallyNote).where(*where).order_by(TallyNote.created_at.desc(), TallyNote.id)
                           .limit(limit).offset(offset)).scalars())
    names = _names(db, group_id, {n.created_by for n in rows})
    return [_note_out(n, user_id, admin, names.get(n.created_by)) for n in rows]


def _note(db: Session, note_id: str, user_id: str) -> tuple[TallyNote, bool]:
    n = db.get(TallyNote, note_id)
    m = core_groups.membership(db, n.group_id, user_id) if n is not None else None
    if n is None or m is None:
        raise NotFound("note not found")
    rules.require_reader(db, n.group_id, user_id)  # an AI member stays out while the group keeps AI out
    return n, m.role == "admin"


def edit_note(db: Session, note_id: str, user_id: str, text: str | None, ai_ok: bool | None) -> dict[str, Any]:
    n, admin = _note(db, note_id, user_id)
    if n.created_by != user_id:
        raise Forbidden("only the person who wrote a note can change it")
    if text is not None and _clean(text) != n.text:
        n.text = _clean(text)
        n.vector = embed_one(n.text)
    if ai_ok is not None:
        n.ai_ok = ai_ok
    db.flush()
    return _note_out(n, user_id, admin, _names(db, n.group_id, {user_id}).get(user_id))


def delete_note(db: Session, note_id: str, user_id: str) -> None:
    n, admin = _note(db, note_id, user_id)
    if n.created_by != user_id and not admin:
        raise Forbidden("only the person who wrote a note or a group admin can delete it")
    db.delete(n)
    db.flush()
