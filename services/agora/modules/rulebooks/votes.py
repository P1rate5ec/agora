"""Proposing, withdrawing and adopting rulebooks, and research-office acknowledgements."""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import service
from .models import Acknowledgement, Rulebook

MAX_ACKS = 10


def propose(db: Session, group_id: str, user_id: str, template: str, params: dict | None) -> Rulebook:
    """One vote at a time per group, so two versions can never race each other to adoption."""
    from agora.modules.governance import api as gov_api
    from agora.modules.moderation import api as moderation_api

    clean = service.validate(template, params)
    gov_api.close_due_votes(db)
    group = service.lock_group(db, group_id)
    if group is None:
        raise NotFound("group not found")
    if group.status == "archived":
        raise Conflict("this group is archived")
    if service.with_status(db, group_id, "proposed"):
        raise Conflict("a rulebook vote is already open for this group; wait for it or withdraw it")
    if not moderation_api.allow_action(db, user_id, "rulebook_propose", 10, 86400):
        raise Conflict("too many rulebook proposals today; try again tomorrow")
    latest = db.scalar(select(func.max(Rulebook.version)).where(Rulebook.group_id == group_id)) or 0
    rb = Rulebook(group_id=group_id, template=template, params=clean, version=latest + 1, status="proposed",
                  proposed_by=user_id)
    db.add(rb)
    db.flush()
    verb = "Amend" if service.active(db, group_id) else "Adopt"
    prop = gov_api.propose(db, group_id, user_id, service.GOV_ACTION, {"rulebook_id": rb.id},
                           f"{verb} IP rulebook: {service.TEMPLATES[template]['name']}")
    rb.proposal_id = prop["id"]
    db.flush()
    return rb


def _of_group(db: Session, group_id: str, rulebook_id: str) -> Rulebook:
    rb = db.get(Rulebook, rulebook_id, populate_existing=True)
    if rb is None or rb.group_id != group_id:
        raise NotFound("rulebook not found")
    return rb


def withdraw(db: Session, group_id: str, rulebook_id: str, user_id: str) -> Rulebook:
    """The proposer or a group admin ends a pending proposal. Its vote can no longer adopt anything."""
    service.lock_group(db, group_id)
    rb = _of_group(db, group_id, rulebook_id)
    m = groups.require_member(db, group_id, user_id)
    if rb.proposed_by != user_id and m.role != "admin":
        raise Forbidden("only the proposer or a group admin can withdraw this proposal")
    if rb.status != "proposed":
        raise Conflict("this proposal is no longer open")
    rb.status = "withdrawn"
    if rb.proposal_id:
        from agora.modules.governance import api as gov_api

        gov_api.cancel_proposal(db, rb.proposal_id, service.GOV_ACTION)
    db.flush()
    return rb


def _tell_members(db: Session, rb: Rulebook, kind: str, title: str) -> None:
    for uid in groups.member_ids(db, rb.group_id, humans_only=True):
        notify(db, uid, kind, title, "", {"group_id": rb.group_id, "rulebook_id": rb.id})


def on_vote_passed(db: Session, proposal: dict) -> dict:
    group = service.lock_group(db, proposal.get("group_id") or "")
    rb = db.get(Rulebook, (proposal.get("payload") or {}).get("rulebook_id"), populate_existing=True)
    # Only the vote this module opened may adopt: a hand-made governance proposal (with its own wording) may not.
    if group is None or rb is None or rb.group_id != group.id or rb.proposal_id != proposal.get("id") \
            or rb.status != "proposed":
        return {"error": "rulebook not found or not pending"}
    old = service.active(db, rb.group_id)
    if group.status == "archived" or (old is not None and old.version > rb.version):
        rb.status = "not_applied" if group.status == "archived" else "outdated"
        db.flush()
        return {"error": "rulebook not applied", "status": rb.status}
    if old is not None:
        old.status = "superseded"
        db.flush()  # one active row per group: free the slot first
    rb.status = "active"
    db.flush()
    events.publish(db, "rulebooks.adopted", {"group_id": rb.group_id, "rulebook_id": rb.id, "template": rb.template,
                                             "version": rb.version})
    _tell_members(db, rb, "rulebooks.adopted", "Your group adopted a new rulebook")
    return {"rulebook_id": rb.id, "status": "active"}


def on_vote_closed(db: Session, proposal_id: str, passed: bool) -> None:
    """A vote that failed (or whose adoption did not happen) must not leave the proposal pending forever."""
    rb = db.scalars(select(Rulebook).where(Rulebook.proposal_id == proposal_id, Rulebook.status == "proposed")).first()
    if rb is None:
        return
    rb.status = "not_applied" if passed else "rejected"
    db.flush()
    _tell_members(db, rb, "rulebooks.not_adopted", "A proposed rulebook was not adopted")


def add_acknowledgement(db: Session, group_id: str, rulebook_id: str, user_id: str, office: str, statement: str,
                        on: date) -> Acknowledgement:
    service.lock_group(db, group_id)
    groups.require_group_admin(db, group_id, user_id)
    rb = _of_group(db, group_id, rulebook_id)
    if rb.status not in ("active", "proposed", "superseded"):
        raise Conflict("this version never took effect")
    office, statement = office.strip(), statement.strip()
    if not office or not statement:
        raise BadRequest("say which office, and what it acknowledged")
    for value in (office, statement):
        try:
            service.check_text(value)
        except ValueError as exc:
            raise BadRequest(str(exc)) from exc
    if on > utcnow().date():
        raise BadRequest("the date cannot be in the future")
    count = db.scalar(select(func.count()).select_from(Acknowledgement).where(Acknowledgement.rulebook_id == rb.id))
    if (count or 0) >= MAX_ACKS:
        raise Conflict("this version already has the maximum number of acknowledgements")
    ack = Acknowledgement(group_id=group_id, rulebook_id=rb.id, office=office, statement=statement,
                          acknowledged_on=on, added_by=user_id)
    db.add(ack)
    db.flush()
    return ack


def delete_acknowledgement(db: Session, group_id: str, ack_id: str, user_id: str) -> None:
    groups.require_group_admin(db, group_id, user_id)
    ack = db.get(Acknowledgement, ack_id)
    if ack is None or ack.group_id != group_id:
        raise NotFound("acknowledgement not found")
    db.delete(ack)
    db.flush()


def ack_dict(a: Acknowledgement) -> dict:
    return {"id": a.id, "rulebook_id": a.rulebook_id, "office": a.office, "statement": a.statement,
            "acknowledged_on": a.acknowledged_on.isoformat(), "added_by": a.added_by,
            "label": "Recorded by a group member. Agora has not checked it."}
