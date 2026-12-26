"""Stalled projects, the group's side: list (with a rights confirmation), match, close, and offer terms."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import common
from .models import HandoverMatch, HandoverProject

log = logging.getLogger("agora.handover")
MAX_MATCHES = 5  # new offers per press
MAX_OFFERS = 15  # people a listing is ever sent to
SHOWN = ("interested", "terms_proposed", "agreed")
PENDING = ("offered", "interested", "terms_proposed")


def _moderation():
    from agora.modules.moderation import api as moderation

    return moderation


def hidden_pair(db: Session, p: HandoverProject, user_id: str) -> bool:
    """A block between this person and someone in the group: the two sides are never shown to each other."""
    people = {*core_groups.member_ids(db, p.group_id), p.created_by}
    return bool(_moderation().blocked_ids(db, user_id) & people)


def locked(db: Session, project_id: str) -> HandoverProject | None:
    """The project, held until this transaction ends. Everything that changes a listing or an offer on it starts here,
    so two people who act at the same moment take turns and the second sees what the first did."""
    db.flush()
    return db.get(HandoverProject, project_id, with_for_update=True, populate_existing=True)


def project_for_member(db: Session, project_id: str, user_id: str, lock: bool = False) -> HandoverProject:
    p = locked(db, project_id) if lock else db.get(HandoverProject, project_id)
    if p is None or not core_groups.is_member(db, p.group_id, user_id):
        raise NotFound("project not found")
    return p


def can_manage(db: Session, p: HandoverProject, user_id: str) -> bool:
    m = core_groups.membership(db, p.group_id, user_id)
    return m is not None and (m.role == "admin" or p.created_by == user_id)


def _require_manager(db: Session, p: HandoverProject, user_id: str) -> None:
    if not can_manage(db, p, user_id):
        raise Forbidden("only the person who listed this project or a group admin can do that")


def matches_of(db: Session, project_id: str) -> list[HandoverMatch]:
    db.flush()
    return list(db.execute(select(HandoverMatch).where(HandoverMatch.project_id == project_id)
                           .order_by(HandoverMatch.created_at).execution_options(populate_existing=True)).scalars())


def project_out(db: Session, p: HandoverProject, viewer_id: str) -> dict:
    matches = matches_of(db, p.id)
    reachable = _moderation().reachable_ids(db, [m.user_id for m in matches])
    # The matched person's identity is shown to the group only once they said they are interested.
    visible = [{"id": m.id, "user_id": m.user_id, "name": common.person_name(db, m.user_id), "status": m.status,
                "terms": m.terms} for m in matches
               if m.status in SHOWN and m.user_id in reachable and not hidden_pair(db, p, m.user_id)]
    return {"id": p.id, "group_id": p.group_id, "title": p.title, "summary": p.summary, "skills": p.skills,
            "credit_offered": p.credit_offered, "status": p.status, "on_board": p.on_board,
            "offered_count": len(matches), "matches": visible, "can_manage": can_manage(db, p, viewer_id)}


def create(db: Session, group_id: str, user_id: str, title: str, summary: str, skills: list[str],
           credit_offered: str, rights_confirmed: bool, on_board: bool = False) -> dict:
    core_groups.require_member(db, group_id, user_id)
    if not rights_confirmed:
        raise BadRequest("confirm that you may offer this work: the group, and any funder or institution, allow it")
    skills = [s.strip()[:80] for s in skills if s.strip()][:15]
    title, credit_offered = title.strip(), credit_offered.strip()
    if not title or not credit_offered:
        raise BadRequest("give a title and say what credit you offer (for example authorship, acknowledgement)")
    common.require_clean(title, summary, credit_offered, *skills)
    if not _moderation().allow_action(db, user_id, "handover.list", 10, 86400):
        raise Conflict("you have listed many projects today; try again tomorrow")
    p = HandoverProject(group_id=group_id, created_by=user_id, title=title, summary=summary.strip(), skills=skills,
                        credit_offered=credit_offered, on_board=on_board, rights_confirmed_at=utcnow())
    db.add(p)
    db.flush()
    return project_out(db, p, user_id)


def list_for_group(db: Session, group_id: str, user_id: str) -> list[dict]:
    core_groups.require_member(db, group_id, user_id)
    rows = db.execute(select(HandoverProject).where(HandoverProject.group_id == group_id)
                      .order_by(HandoverProject.created_at.desc())).scalars()
    return [project_out(db, p, user_id) for p in rows]


def find_matches(db: Session, project_id: str, user_id: str) -> dict:
    p = project_for_member(db, project_id, user_id, lock=True)
    if p.status != "open":
        raise Conflict("this project is not looking for anyone")
    moderation = _moderation()
    if not moderation.allow_action(db, user_id, "handover.match", 5, 86400):
        raise Conflict("you have searched several times today; try again tomorrow")
    members = core_groups.member_ids(db, p.group_id)
    already = {m.user_id for m in matches_of(db, p.id)}
    room = min(MAX_MATCHES, MAX_OFFERS - len(already))
    hits = []
    if room > 0:
        try:
            from agora.modules.matching import api as matching

            hits = matching.search_people(db, " ".join([*p.skills, p.summary]),
                                          exclude_user_ids=[*members, *already], limit=MAX_MATCHES * 2,
                                          viewer_id=user_id)  # skills are typed: public profile parts only
        except Exception:  # noqa: BLE001 - matching unavailable: no new matches
            log.info("matching unavailable for handover project")
    added = 0
    for h in hits:
        uid = h["user_id"]
        person = db.get(User, uid)
        if (added >= room or uid in already or uid in members or person is None or person.is_agent
                or hidden_pair(db, p, uid) or not moderation.may_reach(db, user_id, uid)
                or user_id in moderation.muted_ids(db, uid)):
            continue
        match = HandoverMatch(project_id=p.id, user_id=uid, status="offered")
        db.add(match)
        db.flush()
        already.add(uid)
        notify(db, uid, "handover.offer", "Unfinished work that fits your skills",
               "Open it to see a short anonymous description.", {"match_id": match.id})
        added += 1
    db.flush()
    return {**project_out(db, p, user_id), "new_offers": added}


def _match_in(db: Session, p: HandoverProject, match_id: str) -> HandoverMatch:
    m = db.get(HandoverMatch, match_id, populate_existing=True)
    if m is None or m.project_id != p.id or (m.status in SHOWN and hidden_pair(db, p, m.user_id)):
        raise NotFound("match not found")
    return m


def propose_terms(db: Session, project_id: str, match_id: str, user_id: str, terms: str) -> dict:
    p = project_for_member(db, project_id, user_id, lock=True)
    _require_manager(db, p, user_id)
    m = _match_in(db, p, match_id)
    if p.status != "open" or m.status not in ("interested", "terms_proposed"):
        raise Conflict("terms can only be sent to someone who said they are interested")
    terms = terms.strip()
    if not terms:
        raise BadRequest("write the terms")
    common.require_clean(terms)
    m.terms, m.proposed_by, m.status = terms, user_id, "terms_proposed"
    m.terms_version += 1
    db.flush()
    notify(db, m.user_id, "handover.terms", "Credit terms to review", "Read the terms and accept or decline.",
           {"match_id": m.id})
    return project_out(db, p, user_id)


def decline_match(db: Session, project_id: str, match_id: str, user_id: str) -> dict:
    p = project_for_member(db, project_id, user_id, lock=True)
    _require_manager(db, p, user_id)
    m = _match_in(db, p, match_id)
    if m.status not in ("interested", "terms_proposed"):
        raise Conflict("there is nothing to decline")
    m.status, m.terms = "closed", None
    db.flush()
    notify(db, m.user_id, "handover.declined", "A group went a different way", "The offer is closed.",
           {"match_id": m.id})
    return project_out(db, p, user_id)


def close(db: Session, project_id: str, user_id: str) -> dict:
    """Withdraw the listing. Pending offers end; an agreement already made stays on record."""
    p = project_for_member(db, project_id, user_id, lock=True)
    _require_manager(db, p, user_id)
    if p.status == "closed":
        raise Conflict("already closed")
    p.status = "closed"
    for m in matches_of(db, p.id):
        if m.status in PENDING:
            told = m.status != "offered"
            m.status, m.terms = "closed", None
            if told and not hidden_pair(db, p, m.user_id):
                notify(db, m.user_id, "handover.withdrawn", "A project was withdrawn", "The offer is closed.",
                       {"match_id": m.id})
    db.flush()
    return project_out(db, p, user_id)


def reopen(db: Session, project_id: str, user_id: str) -> dict:
    """Look again, for example when an agreement fell through. The earlier agreement stays on record."""
    p = project_for_member(db, project_id, user_id, lock=True)
    _require_manager(db, p, user_id)
    if p.status == "open":
        raise Conflict("already open")
    p.status = "open"
    for m in matches_of(db, p.id):
        if m.status == "agreed":
            m.status = "ended"
            notify(db, m.user_id, "handover.ended", "A group reopened its project",
                   "Talk to the group if you did not expect this.", {"match_id": m.id})
    db.flush()
    return project_out(db, p, user_id)
