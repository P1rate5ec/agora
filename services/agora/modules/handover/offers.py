"""Stalled projects, the finisher's side: the board, offers, interest, and accepting the terms shown."""
from __future__ import annotations

import logging

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.errors import Conflict, NotFound
from agora.core.notify import notify

from . import common, stalled
from .models import HandoverAgreement, HandoverMatch, HandoverProject

log = logging.getLogger("agora.handover")


def _teaser(p: HandoverProject) -> str:
    return "A group has a stalled project that needs: " + (", ".join(p.skills) or "your skills")


def offer_out(db: Session, m: HandoverMatch, p: HandoverProject) -> dict:
    """What the matched person may see: an anonymous teaser until the terms are agreed."""
    out = {"id": m.id, "status": m.status, "skills": p.skills, "credit_offered": p.credit_offered,
           "terms": m.terms if m.status in ("terms_proposed", "agreed") else None,
           "terms_version": m.terms_version, "teaser": _teaser(p)}
    if m.status == "agreed":
        contact = None
        if m.proposed_by and not stalled.hidden_pair(db, p, m.user_id):
            contact = {"user_id": m.proposed_by, "display_name": common.person_name(db, m.proposed_by)}
        out.update(title=p.title, summary=p.summary, group_id=p.group_id, group_name=common.group_name(db, p.group_id),
                   project_id=p.id, contact=contact)
    return out


def my_offers(db: Session, user_id: str) -> list[dict]:
    rows = db.execute(select(HandoverMatch).where(HandoverMatch.user_id == user_id)
                      .order_by(HandoverMatch.created_at.desc())).scalars().all()
    out = []
    for m in rows:
        p = db.get(HandoverProject, m.project_id)
        if p is not None:
            out.append(offer_out(db, m, p))
    return out


def board(db: Session, user_id: str) -> list[dict]:
    """Anonymous listings their group chose to show to everyone. Blocks do not filter this list: a listing that
    vanished after a block would say who is behind it."""
    from agora.modules.moderation import api as moderation

    rows = db.execute(select(HandoverProject).where(HandoverProject.status == "open", HandoverProject.on_board)
                      .order_by(HandoverProject.created_at.desc()).limit(100)).scalars().all()
    mine = {m.project_id: m.status for m in db.execute(
        select(HandoverMatch).where(HandoverMatch.user_id == user_id)).scalars()}
    reachable = moderation.reachable_ids(db, [p.created_by for p in rows])
    return [{"id": p.id, "teaser": _teaser(p), "skills": p.skills, "credit_offered": p.credit_offered,
             "my_status": mine.get(p.id)} for p in rows
            if p.created_by in reachable and not core_groups.is_member(db, p.group_id, user_id)]


def _tell_group(db: Session, p: HandoverProject, kind: str, title: str, body: str) -> None:
    for uid in core_groups.member_ids(db, p.group_id, humans_only=True):
        if stalled.can_manage(db, p, uid):
            notify(db, uid, kind, title, body, {"project_id": p.id, "group_id": p.group_id})


def offer_to_finish(db: Session, project_id: str, user_id: str) -> dict:
    """From the board: "I can finish this"."""
    from agora.modules.moderation import api as moderation

    p = stalled.locked(db, project_id)
    if p is None or p.status != "open" or not p.on_board or core_groups.is_member(db, p.group_id, user_id):
        raise NotFound("listing not found")
    m = db.execute(select(HandoverMatch).where(
        HandoverMatch.project_id == p.id, HandoverMatch.user_id == user_id)).scalar_one_or_none()
    if m is not None and m.status != "offered":
        raise Conflict("you already answered this one")
    if m is None:
        if not moderation.allow_action(db, user_id, "handover.offer", 10, 86400):
            raise Conflict("you have made several offers today; try again tomorrow")
        m = HandoverMatch(project_id=p.id, user_id=user_id, status="offered")
        db.add(m)
        db.flush()
    return express_interest(db, m.id, user_id, True)


def _mine(db: Session, match_id: str, user_id: str) -> tuple[HandoverMatch, HandoverProject]:
    m = db.get(HandoverMatch, match_id)
    if m is None or m.user_id != user_id:
        raise NotFound("offer not found")
    p = stalled.locked(db, m.project_id)
    if p is None:
        raise NotFound("offer not found")
    db.refresh(m)
    return m, p


def _move(db: Session, m: HandoverMatch, allowed: tuple[str, ...], **values) -> None:
    """Change the match only if nobody else has changed it since it was read."""
    res = db.execute(update(HandoverMatch).where(
        HandoverMatch.id == m.id, HandoverMatch.status.in_(allowed), HandoverMatch.terms_version == m.terms_version)
        .values(**values).execution_options(synchronize_session=False))
    if res.rowcount != 1:  # type: ignore[attr-defined]
        raise Conflict("this offer changed; reload and look again")
    db.refresh(m)


def express_interest(db: Session, match_id: str, user_id: str, interested: bool) -> dict:
    """Say yes to hearing terms, or say no / step back at any point before agreeing."""
    m, p = _mine(db, match_id, user_id)
    allowed = ("offered",) if interested else stalled.PENDING
    if m.status not in allowed or p.status != "open":
        raise Conflict("this offer is closed" if m.status in ("closed", "ended") else "already answered")
    was = m.status
    _move(db, m, allowed, status="interested" if interested else "declined", terms=None)
    if not stalled.hidden_pair(db, p, user_id):
        if interested:
            _tell_group(db, p, "handover.interest", "Someone can finish your stalled project",
                        "Send them credit terms to continue.")
        elif was != "offered":
            _tell_group(db, p, "handover.declined", "Someone stepped back from your project", "You can look again.")
    return offer_out(db, m, p)


def _mirror_to_ledger(db: Session, p: HandoverProject, m: HandoverMatch) -> str | None:
    """Also record the agreement in the contribution ledger when that feature is on. Never blocks the agreement."""
    try:
        from agora.modules.ledger import api as ledger

        recorder = m.proposed_by if m.proposed_by and core_groups.is_member(db, p.group_id, m.proposed_by) else p.created_by
        with db.begin_nested():
            entry = ledger.log_contribution(
                db, p.group_id, p.id, recorder, "other",
                f"Credit agreement (handover) with {common.person_name(db, m.user_id)}: {m.terms}"[:2000])
        return entry.get("id")
    except Exception as exc:  # noqa: BLE001 - the agreement is already kept here
        log.info("handover agreement not copied to the ledger (%s)", type(exc).__name__)
        return None


def answer_terms(db: Session, match_id: str, user_id: str, accept: bool, terms_version: int | None = None) -> dict:
    m, p = _mine(db, match_id, user_id)
    if m.status != "terms_proposed" or not m.terms or p.status != "open":
        raise Conflict("there are no terms to answer")
    if terms_version is not None and terms_version != m.terms_version:
        raise Conflict("the terms changed; read the new ones before answering")
    if not accept:
        _move(db, m, ("terms_proposed",), status="interested", terms=None)
        _tell_group(db, p, "handover.declined", "Your credit terms were declined", "You can send new terms.")
        return offer_out(db, m, p)
    if stalled.hidden_pair(db, p, user_id):
        _move(db, m, ("terms_proposed",), status="closed", terms=None)
        return {**offer_out(db, m, p), "notice": "This offer is no longer available."}
    if not m.proposed_by or not core_groups.is_member(db, p.group_id, m.proposed_by):
        _move(db, m, ("terms_proposed",), status="interested", terms=None)
        return {**offer_out(db, m, p), "notice": "Those terms are no longer on offer. The group can send new ones."}
    # One agreement per listing: whoever moves the project out of "open" first has it.
    res = db.execute(update(HandoverProject).where(HandoverProject.id == p.id, HandoverProject.status == "open")
                     .values(status="agreed").execution_options(synchronize_session=False))
    if res.rowcount != 1:  # type: ignore[attr-defined]
        raise Conflict("this project is no longer open")
    db.refresh(p)
    _move(db, m, ("terms_proposed",), status="agreed")
    m.ledger_entry_id = _mirror_to_ledger(db, p, m)
    db.add(HandoverAgreement(project_id=p.id, match_id=m.id, finisher_id=m.user_id, proposed_by=m.proposed_by,
                             terms=m.terms, ledger_entry_id=m.ledger_entry_id))
    for other in stalled.matches_of(db, p.id):
        if other.id != m.id and other.status in stalled.PENDING:
            told = other.status != "offered"
            other.status, other.terms = "closed", None
            if told and not stalled.hidden_pair(db, p, other.user_id):
                notify(db, other.user_id, "handover.declined", "A project was taken on", "The offer is closed.",
                       {"match_id": other.id})
    db.flush()
    _tell_group(db, p, "handover.agreed", "Credit terms agreed", "The project details are now shared with them.")
    return offer_out(db, m, p)
