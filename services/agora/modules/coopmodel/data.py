"""Data entries: a description and a fingerprint of a dataset, never the data. pending -> active (another group checked
the entry) | rejected; pending | active -> withdrawn. Only active entries count for votes, rounds and shares."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.notify import notify

from . import access, exits, rounds, rules
from .access import get_coop, members
from .models import CMContribution, CMCoop, CMModelVersion

log = logging.getLogger("agora.coopmodel")
MAX_UNITS = 1_000_000_000


def add_contribution(db: Session, user_id: str, coop_id: str, group_id: str, name: str, descriptor: dict[str, Any],
                     sha256: str, weight: int) -> CMContribution:
    access.require_view(db, get_coop(db, coop_id), user_id)
    coop = access.lock_coop(db, coop_id)
    seat = access.require_seat(db, coop, user_id, group_id)
    access.require_open(coop)
    if seat.member.leaving_at is not None:
        raise Conflict("your group gave notice to leave and cannot add data")
    sha = rules.check_sha(sha256)
    if isinstance(weight, bool) or not 1 <= weight <= MAX_UNITS:
        raise BadRequest(f"the number of records must be from 1 to {MAX_UNITS}")
    rules.limit(db, user_id, "contribute", 100)
    alone = len(members(db, coop.id)) == 1  # nobody else to check it yet; later members see it before they apply
    c = CMContribution(coop_id=coop.id, group_id=group_id, submitted_by=user_id, sha256=sha, weight=weight,
                       name=rules.clean(name, "the name", 200, required=True), descriptor=rules.descriptor(descriptor),
                       status="active" if alone else "pending")
    if db.execute(select(CMModelVersion.id).where(CMModelVersion.coop_id == coop.id, CMModelVersion.sha256 == sha)).first():
        raise Conflict("this file is one of the co-op's own models")
    try:
        with db.begin_nested():
            db.add(c)
            db.flush()
    except IntegrityError as exc:
        raise Conflict("this exact file is already listed in this co-op") from exc
    c.seal_id = _seal(db, user_id, c, coop)
    if not alone:
        access.tell_reps(db, coop, "check_data", "A group listed new data: please check the entry",
                         {"contribution_id": c.id}, {group_id})
    db.flush()
    return c


def _seal(db: Session, user_id: str, c: CMContribution, coop: CMCoop) -> str | None:
    """Time-stamp the hash. The entry stands without it (the page then says "no time stamp")."""
    try:
        with db.begin_nested():
            from agora.modules.seal import api as seal

            return seal.seal_hash(db, user_id, c.sha256, "coop_dataset", {"coop_id": coop.id})["seal_id"]
    except Exception as exc:  # noqa: BLE001 - optional module; members see that the time stamp is missing
        log.warning("dataset hash not sealed (%s)", type(exc).__name__)
        return None


def _locked_contribution(db: Session, user_id: str, contribution_id: str) -> tuple[CMCoop, CMContribution]:
    c = db.get(CMContribution, contribution_id)
    coop = db.get(CMCoop, c.coop_id) if c else None
    if c is None or coop is None or not access.seats(db, coop, user_id):
        raise NotFound("data entry not found")
    coop = access.lock_coop(db, c.coop_id)
    return coop, db.execute(select(CMContribution).where(CMContribution.id == contribution_id)
                            .execution_options(populate_existing=True)).scalar_one()


def check_contribution(db: Session, user_id: str, contribution_id: str, accept: bool, note: str = "") -> CMContribution:
    """Another member group agrees that the entry (above all its size) is right. Only then does it count: the sizes
    decide shares and votes, and a group would otherwise set its own."""
    coop, c = _locked_contribution(db, user_id, contribution_id)
    rep = access.require_rep(db, coop, user_id)
    access.require_open(coop)
    if rep.group_id == c.group_id:
        raise Forbidden("another group must check your data entry")
    if c.status != "pending":
        raise Conflict("this entry was already checked")
    c.status, c.checked_by_group = ("active" if accept else "rejected"), rep.group_id
    c.note = rules.clean(note, "the reason", 500, required=not accept)
    owner = exits.member_of(db, coop.id, c.group_id)
    if owner.rep_user_id:
        notify(db, owner.rep_user_id, "coopmodel.data_checked", "Your data entry was accepted" if accept else
               "Your data entry was sent back", coop.name, {"coop_id": coop.id, "contribution_id": c.id})
    db.flush()
    return c


def withdraw_contribution(db: Session, user_id: str, contribution_id: str) -> CMContribution:
    coop, c = _locked_contribution(db, user_id, contribution_id)
    access.require_seat(db, coop, user_id, c.group_id)
    if c.status not in ("active", "pending"):
        raise Conflict("this entry is no longer in use")
    was_active, c.status = c.status == "active", "withdrawn"
    db.flush()
    if was_active:
        rounds.drop_data(db, coop, [c], left=False)
        access.tell_reps(db, coop, "data_withdrawn", "A group withdrew data: do not use it in new training",
                         {"contribution_id": c.id}, {c.group_id})
    return c
