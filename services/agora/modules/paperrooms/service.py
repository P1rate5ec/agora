"""Paper rooms: open one, look at it, its summary, leave it. Who may enter: joining.py."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User

from . import joining
from .generate import AI_LABEL, STARTER_QUESTIONS, generate_summary
from .identifiers import PaperId, parse_identifier
from .joining import MISSING, _find_existing, _may_join, join_room  # noqa: F401  (used by other suites)
from .links import extract_links
from .models import MemberPref, PaperRoom
from .resolver import manual_key, resolve_metadata, typed_metadata
from .text import chat_line

CREATE_LIMIT_PER_HOUR = 20
LOOKUPS_PER_HOUR = 60
REGEN_COOLDOWN = timedelta(minutes=5)
RETRY_COOLDOWN = timedelta(seconds=30)  # after a failed attempt
AUDIENCES = ("mine", "network")
HIDE_SUMMARY = "hide_summary"


class TooMany(HTTPException):
    def __init__(self, why: str) -> None:
        super().__init__(status_code=429, detail=why)


def limit(db: Session, user_id: str, action: str, count: int, seconds: int, message: str) -> None:
    from agora.modules.moderation import api as mod

    if not mod.allow_action(db, user_id, f"paperrooms.{action}", count, seconds):
        raise TooMany(message)


def lock_user(db: Session, user_id: str) -> None:
    """One room creation at a time per person, so a double tap cannot open two rooms (Postgres row lock)."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(User.id).where(User.id == user_id).with_for_update())


def _ids(meta: dict[str, Any], key: str = "") -> list[tuple[str, str]]:
    out = [(c, meta[c]) for c in ("doi", "arxiv_id") if meta.get(c)]
    return out or ([("key", key)] if key else [])


# ---------------------------------------------------------------- find and open
def look_up(db: Session, identifier: str, user_id: str) -> dict[str, Any]:
    """Before opening a room: was the paper found, am I in a room for it, is a connection's open room there to join?"""
    pid = parse_identifier(identifier)
    limit(db, user_id, "lookup", LOOKUPS_PER_HOUR, 3600, "That is a lot of lookups. Please try again in a while.")
    meta = resolve_metadata(db, pid)
    ids = _ids(meta)
    mine = joining.my_room_for(db, ids, user_id)
    return {"found": meta["resolved"], "doi": meta["doi"], "arxiv_id": meta["arxiv_id"],
            "paper": {k: meta[k] for k in ("title", "authors", "year", "url")} | {"has_abstract": bool(meta["abstract"])}
            if meta["resolved"] else None,
            "my_room_id": mine.id if mine else None, "open_rooms": joining.open_rooms(db, user_id, ids)}


def room_for_paper_obj(db: Session, identifier: str | None, creator_id: str, audience: str = "mine",
                       details: dict[str, Any] | None = None, ai_summary: bool | None = None,
                       join_existing: bool = False) -> tuple[PaperRoom, bool]:
    """Returns (room, created). The person's own room for the same paper is reused; someone else's only when they
    asked for it (`join_existing`). `details` = typed in by the member. `ai_summary`: None means yes for a paper that
    was looked up (its public abstract) and no for text the member typed (nothing of theirs goes to AI unasked)."""
    if audience not in AUDIENCES:
        raise BadRequest("audience must be 'mine' or 'network'")
    pid: PaperId | None = parse_identifier(identifier) if (identifier or "").strip() else None
    if pid is None and not details:
        raise BadRequest("Paste a DOI or arXiv link, or type in the paper's details.")
    search = "network" if join_existing else "mine"
    first = _ids({"doi": pid.doi, "arxiv_id": pid.arxiv_id}) if pid else []
    existing = _find_existing(db, first, creator_id, search)
    if existing:
        return existing, False
    _check_creation_limit(db, creator_id)
    meta = typed_metadata(db, details, pid) if details else resolve_metadata(db, pid)  # type: ignore[arg-type]
    key = pid.key if pid else manual_key(meta["title"], meta["year"])
    want_ai = (not details) if ai_summary is None else ai_summary
    made = generate_summary(meta["title"], meta["abstract"], db, creator_id) if want_ai else _no_summary()
    lock_user(db, creator_id)
    existing = _find_existing(db, _ids(meta, key), creator_id, search)
    if existing:
        return existing, False
    _check_creation_limit(db, creator_id)
    title = meta["title"]
    group = groups.create_group(db, f"Paper: {chat_line(title, 150)}", creator_id, description=meta["url"][:500],
                                kind="paper_room", meta={"paper_key": key})
    room = PaperRoom(
        group_id=group.id, created_by=creator_id, key=key, doi=meta["doi"], arxiv_id=meta["arxiv_id"], title=title,
        abstract=meta["abstract"], authors=meta["authors"], year=meta["year"], url=meta["url"],
        references=meta["references"], openalex_id=meta["openalex_id"], audience=audience,
        details_source="member" if details else "found" if meta["resolved"] else "none",
        links=extract_links(meta["abstract"], *meta["links"], meta["url"]), last_regen_at=utcnow())
    _store_summary(room, made)
    db.add(room)
    db.flush()
    _post_opening(db, room)
    return room, True


def _check_creation_limit(db: Session, creator_id: str) -> None:
    recent = db.execute(select(func.count()).select_from(PaperRoom).where(
        PaperRoom.created_by == creator_id, PaperRoom.created_at > utcnow() - timedelta(hours=1))).scalar_one()
    if recent >= CREATE_LIMIT_PER_HOUR:
        raise TooMany("You opened many paper rooms in the last hour. Please try again later.")


def _no_summary() -> dict[str, Any]:
    return {"summary": "", "questions": list(STARTER_QUESTIONS), "questions_ai": False, "state": "off"}


def _store_summary(room: PaperRoom, made: dict[str, Any]) -> None:
    room.summary, room.questions = made["summary"], made["questions"]
    room.questions_ai, room.summary_state = made["questions_ai"], made["state"]


def _post_opening(db: Session, room: PaperRoom) -> None:
    lines = [f"**{chat_line(room.title, 500)}**", room.url]
    if room.summary:
        lines += ["", "**Summary**", chat_line(room.summary), f"*{AI_LABEL}*"]
    lines += ["", "**Key questions**" + (" (written by AI)" if room.questions_ai else "")]
    lines += [f"{i}. {chat_line(q, 300)}" for i, q in enumerate(room.questions, 1)]
    if room.links:
        lines += ["", "**Linked code and data**"] + [f"- {x['kind']}: {x['url']}" for x in room.links]
    groups.post_to_group(db, room.group_id, "\n".join(lines), topic="Paper")


# ---------------------------------------------------------------- look at
def get_room_for_member(db: Session, room_id: str, user_id: str) -> PaperRoom:
    room = db.get(PaperRoom, room_id)
    if room is None or not groups.is_member(db, room.group_id, user_id):
        raise NotFound(MISSING)  # same answer for non-members: no existence leak
    return room


def _is_host(db: Session, room: PaperRoom, user_id: str) -> bool:
    m = groups.membership(db, room.group_id, user_id)
    return m is not None and m.role == "admin"


def people(db: Session, group_id: str, viewer_id: str) -> list[dict[str, Any]]:
    from agora.modules.profile import api as profile

    rows = db.execute(select(User, GroupMember.role).join(GroupMember, GroupMember.user_id == User.id).where(
        GroupMember.group_id == group_id, GroupMember.left_at.is_(None)).order_by(GroupMember.joined_at)).all()
    names = profile.visible_names(db, [u.id for u, _ in rows if not u.is_agent], viewer_id)
    return [{"user_id": u.id, "is_agent": u.is_agent, "host": role == "admin", "is_me": u.id == viewer_id,
             "display_name": u.display_name if u.is_agent or u.id == viewer_id else names.get(u.id, "A member"),
             "linkable": u.id == viewer_id or u.id in names} for u, role in rows]


def room_view(db: Session, room: PaperRoom, viewer_id: str) -> dict[str, Any]:
    members = people(db, room.group_id, viewer_id)
    names = {m["user_id"]: m["display_name"] for m in members}
    group = db.get(Group, room.group_id)
    author = room.member_summary_by
    return {
        "id": room.id, "group_id": room.group_id, "audience": room.audience,
        "archived": group is not None and group.status == "archived", "is_host": _is_host(db, room, viewer_id),
        "paper": {"title": room.title, "abstract": room.abstract, "authors": room.authors, "year": room.year,
                  "doi": room.doi, "arxiv_id": room.arxiv_id, "url": room.url, "details": room.details_source,
                  "can_edit": room.details_source != "found" and room.created_by == viewer_id},
        "summary": room.summary, "summary_is_ai": bool(room.summary), "summary_state": room.summary_state,
        "summary_hidden": has_pref(db, viewer_id, HIDE_SUMMARY, room.id),
        "member_summary": {"text": room.member_summary, "by": names.get(author or "", "A former member"),
                           "mine": author == viewer_id} if room.member_summary else None,
        "questions": room.questions, "questions_are_ai": room.questions_ai, "links": room.links, "members": members,
    }


def network_citers(db: Session, room: PaperRoom, viewer_id: str) -> list[dict[str, Any]]:
    """Which of the viewer's own connections wrote or cited this paper. Computed for this viewer, never stored or
    posted. "wrote" needs an import verified against the member's ORCID sign-in; a match that rests on a work only
    claimed by the member is marked `confirmed: False` and never called authorship."""
    from agora.modules.moderation import api as mod

    if not room.doi:
        return []
    try:
        from agora.modules.integrations import api as integrations

        raw = [i.get("user_id") if isinstance(i, dict) else i for i in integrations.cited_by_users(db, room.doi) or []]
        conns = set(joining._connections(db, viewer_id))
        ids = [u for u in raw if isinstance(u, str) and u in conns and u != viewer_id and mod.may_reach(db, viewer_id, u)][:50]
        from agora.modules.profile import api as profile

        names = profile.visible_names(db, ids, viewer_id)
        out = []
        for uid in (i for i in ids if i in names):
            works = integrations.works_for(db, uid)
            same = [w for w in works if (w.get("doi") or "").lower() == room.doi]
            wrote = any(w.get("unverified") is False for w in same)
            confirmed = wrote or (not same and all(w.get("unverified") is False for w in works))
            out.append({"user_id": uid, "display_name": names[uid], "relation": "wrote" if wrote else "cited",
                        "confirmed": confirmed})
        return out
    except Exception:  # noqa: BLE001 - an extra, never a reason for the room not to open
        return []


def list_rooms(db: Session, user_id: str, count: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    rows = db.execute(select(PaperRoom, Group.status).join(Group, Group.id == PaperRoom.group_id)
                      .join(GroupMember, GroupMember.group_id == Group.id)
                      .where(GroupMember.user_id == user_id, GroupMember.left_at.is_(None))
                      .order_by(PaperRoom.created_at.desc(), PaperRoom.id).limit(count).offset(offset)).all()
    gids = [r.group_id for r, _ in rows]
    sizes = dict(db.execute(select(GroupMember.group_id, func.count()).where(
        GroupMember.group_id.in_(gids), GroupMember.left_at.is_(None)).group_by(GroupMember.group_id)).all()) if gids else {}
    return [{"id": r.id, "group_id": r.group_id, "title": r.title, "doi": r.doi, "arxiv_id": r.arxiv_id, "year": r.year,
             "authors": (r.authors or [])[:3], "people": sizes.get(r.group_id, 0), "audience": r.audience,
             "archived": status == "archived"} for r, status in rows]


# ---------------------------------------------------------------- change
def set_audience(db: Session, room_id: str, user_id: str, audience: str) -> PaperRoom:
    room = get_room_for_member(db, room_id, user_id)
    if not _is_host(db, room, user_id):
        raise Forbidden("Only the host can change who may join.")
    if audience not in AUDIENCES:
        raise BadRequest("audience must be 'mine' or 'network'")
    room.audience, room.created_by = audience, user_id  # the door follows the connections of whoever opened it
    db.flush()
    return room


def set_details(db: Session, room_id: str, user_id: str, details: dict[str, Any]) -> PaperRoom:
    """Fill in a paper that was not found. Only its host, and never over details that were looked up."""
    room = get_room_for_member(db, room_id, user_id)
    if room.created_by != user_id:
        raise Forbidden("Only the person who opened this room can change the paper's details.")
    if room.details_source == "found":
        raise BadRequest("These details come from the paper's public record and cannot be changed here.")
    meta = typed_metadata(db, details, PaperId(doi=room.doi, arxiv_id=room.arxiv_id) if room.doi or room.arxiv_id else None)
    room.title, room.abstract, room.authors, room.year = meta["title"], meta["abstract"], meta["authors"], meta["year"]
    room.url, room.details_source = meta["url"], "member"
    room.links = extract_links(meta["abstract"], meta["url"])
    if room.summary_state != "ready":
        _store_summary(room, _no_summary())
    db.flush()
    return room


def leave_room(db: Session, room_id: str, user_id: str) -> None:
    """Leave. When the only host leaves, the person who has been there longest becomes host and the door closes (they
    never offered it to their own connections); they can open it again."""
    from agora.modules.groups import api as gapi

    room = get_room_for_member(db, room_id, user_id)
    gapi.lock_group(db, room.group_id)
    rows = db.execute(select(GroupMember, User).join(User, User.id == GroupMember.user_id).where(
        GroupMember.group_id == room.group_id, GroupMember.left_at.is_(None)).order_by(GroupMember.joined_at)).all()
    others = [(m, u) for m, u in rows if m.user_id != user_id and not u.is_agent and u.status == "active"]
    if others and not any(m.role == "admin" for m, _ in others):
        heir = others[0][0]
        heir.role = "admin"
        events.publish(db, "group.role_changed", {"group_id": room.group_id, "user_id": heir.user_id, "role": "admin"})
        room.created_by, room.audience = heir.user_id, "mine"
    groups.remove_member(db, room.group_id, user_id)


def regenerate(db: Session, room_id: str, user_id: str) -> PaperRoom:
    room = get_room_for_member(db, room_id, user_id)
    if room.details_source == "member" and room.created_by != user_id:
        raise Forbidden("Only the person who typed in this paper's details can ask for an AI summary of them.")
    limit(db, user_id, "summary", 10, 3600, "That is a lot of summaries. Please try again in a while.")
    now, last = utcnow(), room.last_regen_at
    if last is not None:
        last = last if last.tzinfo else last.replace(tzinfo=now.tzinfo)
        if now - last < (REGEN_COOLDOWN if room.summary_state == "ready" else RETRY_COOLDOWN):
            raise TooMany("A summary was made a moment ago. Please wait a few minutes.")
    room.last_regen_at = now
    made = generate_summary(room.title, room.abstract, db, user_id)
    if made["state"] == "ready" or not room.summary:  # a failed attempt never removes a summary that works
        _store_summary(room, made)
    db.flush()
    if made["state"] == "ready":
        groups.post_to_group(db, room.group_id, f"**New summary**\n{chat_line(room.summary)}\n*{AI_LABEL}*", topic="Paper")
    return room


def write_summary(db: Session, room_id: str, user_id: str, text: str) -> PaperRoom:
    """A member's own summary, shown to everyone in place of the AI text (which stays one tap away)."""
    from agora.modules.moderation import api as mod

    room = get_room_for_member(db, room_id, user_id)
    if room.member_summary and room.member_summary_by != user_id and not _is_host(db, room, user_id):
        raise Forbidden("Someone already wrote a summary. Only they or the host can change it.")
    clean = text.strip()
    if clean and not mod.check_text(clean)[0]:
        raise BadRequest("This text was not accepted by the content filter. Please reword it.")
    room.member_summary, room.member_summary_by = clean, user_id if clean else None
    db.flush()
    return room


# ---------------------------------------------------------------- one member's switches
def has_pref(db: Session, user_id: str, kind: str, ref_id: str) -> bool:
    return db.execute(select(MemberPref.id).where(MemberPref.user_id == user_id, MemberPref.kind == kind,
                                                  MemberPref.ref_id == ref_id)).first() is not None


def set_pref(db: Session, user_id: str, kind: str, ref_id: str, on: bool) -> bool:
    from sqlalchemy.exc import IntegrityError

    row = db.execute(select(MemberPref).where(MemberPref.user_id == user_id, MemberPref.kind == kind,
                                              MemberPref.ref_id == ref_id)).scalar_one_or_none()
    if on and row is None:
        try:
            with db.begin_nested():
                db.add(MemberPref(user_id=user_id, kind=kind, ref_id=ref_id))
        except IntegrityError:  # a second tap got there first
            pass
    elif not on and row is not None:
        db.delete(row)
    db.flush()
    return on


def hide_summary(db: Session, room_id: str, user_id: str, hidden: bool) -> bool:
    room = get_room_for_member(db, room_id, user_id)
    return set_pref(db, user_id, HIDE_SUMMARY, room.id, hidden)
