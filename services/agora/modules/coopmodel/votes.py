"""Decisions: a vote in the council through governance, with the terms, voters and units frozen when it opens.

Governance counts one representative, one vote. Before a passed vote takes effect this module counts again
(`_count`): only votes of representatives count, one per member group, for groups that are still members, by the
frozen units when the rulebook says so. Both counts must pass."""
from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.notify import notify

from . import access
from .models import CMContribution, CMCoop, CMDecision, CMMember

log = logging.getLogger("agora.coopmodel")

ACTIONS = ("admit_member", "start_round", "release_model", "license_outsider", "distribute_revenue", "end_license",
           "change_rulebook", "dissolve")
EVERY_GROUP = ("change_rulebook", "dissolve")  # each member group must say yes
Handler = Callable[[Session, dict[str, Any]], dict[str, Any]]


def flag_on() -> bool:
    return os.environ.get("AGORA_FLAG_COOPMODEL", "0") == "1"


def live_contributions(db: Session, coop_id: str) -> list[CMContribution]:
    """Checked data of groups that are members now and have not given notice."""
    live = {m.group_id for m in access.members(db, coop_id) if m.leaving_at is None}
    rows = db.execute(select(CMContribution).where(CMContribution.coop_id == coop_id, CMContribution.status == "active")
                      .order_by(CMContribution.created_at, CMContribution.id)).scalars()
    return [c for c in rows if c.group_id in live]


def units_of(rows: list[CMContribution]) -> dict[str, int]:
    units: dict[str, int] = {}
    for c in rows:
        units[c.group_id] = units.get(c.group_id, 0) + c.weight
    return units


def active_units(db: Session, coop_id: str) -> dict[str, int]:
    return units_of(live_contributions(db, coop_id))


def by_proposal(db: Session, proposal_id: str) -> CMDecision | None:
    return db.execute(select(CMDecision).where(CMDecision.proposal_id == proposal_id)
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def open_decisions(db: Session, coop_id: str) -> list[CMDecision]:
    return list(db.execute(select(CMDecision).where(CMDecision.coop_id == coop_id, CMDecision.status == "open")).scalars())


def open_vote(db: Session, coop: CMCoop, rep: CMMember, user_id: str, action: str, subject_id: str,
              payload: dict[str, Any], title: str) -> dict[str, Any]:
    """Call with the co-op locked and the payload checked (service.propose)."""
    if any(d.action == action and d.subject_id == subject_id for d in open_decisions(db, coop.id)):
        raise Conflict("a vote about this is already open")
    from agora.modules.governance import api as gov

    data = live_contributions(db, coop.id)
    p = gov.propose(db, coop.council_group_id, user_id, f"coopmodel_{action}", {**payload, "coop_id": coop.id}, title)
    d = CMDecision(coop_id=coop.id, proposal_id=p["id"], action=action, subject_id=subject_id, title=title, payload=payload,
                   proposer_id=user_id, group_id=rep.group_id, closes_at=p["closes_at"],
                   voters={m.rep_user_id: m.group_id for m in access.members(db, coop.id) if m.rep_user_id},
                   units=units_of(data), contribution_ids=[c.id for c in data] if action == "start_round" else [])
    db.add(d)
    db.flush()
    return {**p, "decision_id": d.id}


def _choices(db: Session, d: CMDecision) -> dict[str, str]:
    """group_id -> choice, from the representatives' votes only."""
    from agora.modules.governance.models import GovVote

    rows = db.execute(select(GovVote).where(GovVote.proposal_id == d.proposal_id)).scalars()
    return {d.voters[v.user_id]: v.choice for v in rows if v.user_id in d.voters}


def _count(db: Session, coop: CMCoop, d: CMDecision, rules: dict[str, Any]) -> None:
    now = {m.group_id for m in access.members(db, coop.id)}
    entitled = {g for g in d.voters.values() if g in now}
    votes = {g: c for g, c in _choices(db, d).items() if g in entitled}
    if d.action in EVERY_GROUP:
        if any(votes.get(g) != "yes" for g in now):
            raise Forbidden("this needs a yes from every member group")
        return
    if not entitled or len(votes) < float(rules.get("quorum", 0.5)) * len(entitled) or not votes:
        raise Forbidden("too few member groups voted")
    weights = {g: 1 for g in votes}
    by_units = coop.rulebook.get("voting_weights") == "contribution" and any(d.units.get(g, 0) > 0 for g in entitled)
    if by_units:  # a group without checked data has no weight, unless nobody has any yet
        weights = {g: int(d.units.get(g, 0)) for g in votes}
    yes = sum(w for g, w in weights.items() if votes[g] == "yes")
    no = sum(w for g, w in weights.items() if votes[g] == "no")
    rule = rules.get("threshold", "simple")
    ok = {"two_thirds": yes > 0 and yes * 3 >= (yes + no) * 2,
          "unanimous": all(votes.get(g) == "yes" for g in entitled)}.get(rule, yes > no)
    if not ok:
        raise Forbidden("the contribution-weighted tally did not pass" if by_units else "the member groups did not agree")


def _reason(exc: HTTPException) -> str:
    if isinstance(exc.detail, dict):
        return "a feature this needs is not switched on here"
    return str(exc.detail)[:500]


def counted(action: str, apply: Handler) -> Handler:
    """Wrap a handler for governance. Runs once per vote, under the co-op lock; a refusal undoes everything the handler
    did and is kept with its reason, so members see why a passed vote had no effect."""

    def run(db: Session, p: dict[str, Any]) -> dict[str, Any]:
        d = by_proposal(db, p["id"])
        if d is None or not flag_on():
            # Opened in some other group, or around this module: nothing was frozen, so nothing may happen.
            raise Forbidden("this vote was not opened from a co-op")
        coop = access.lock_coop(db, d.coop_id)
        d = by_proposal(db, p["id"])
        if d is None or d.status != "open" or d.action != action:
            return dict(d.result) if d else {}
        try:
            with db.begin_nested():
                if p["group_id"] != coop.council_group_id:
                    raise Forbidden("this vote did not come from the co-op's council")
                access.require_open(coop)
                _count(db, coop, d, p.get("rules") or {})
                result = apply(db, {**p, "payload": {**d.payload, "coop_id": coop.id}})
            d = by_proposal(db, p["id"])
            assert d is not None
            d.status, d.result, d.outcome = "applied", result, ""
            access.tell_reps(db, coop, "decided", "A vote passed and took effect", {"decision_id": d.id})
        except HTTPException as exc:
            result = {"error": type(exc).__name__, "reason": _reason(exc)}
            d = by_proposal(db, p["id"])
            assert d is not None
            d.status, d.result, d.outcome = "not_applied", result, result["reason"]
            access.tell_reps(db, coop, "not_applied", "A vote passed but could not be carried out", {"decision_id": d.id})
        db.flush()
        return result

    return run


def close_rejected(db: Session, d: CMDecision) -> None:
    """The vote ended without passing."""
    if d.status != "open":
        return
    d.status, d.outcome = "rejected", "The vote did not pass."
    if d.action == "admit_member":
        m = db.get(CMMember, d.subject_id)
        if m is not None and m.status == "pending":
            m.status = "declined"
            coop = access.get_coop(db, d.coop_id)
            notify(db, m.rep_user_id, "coopmodel.application_declined", "The co-op did not accept your group", coop.name,
                   {"coop_id": coop.id})
    db.flush()


def sync(db: Session, coop: CMCoop) -> None:
    """Catch up with votes that ended while this module was switched off."""
    from agora.modules.governance import api as gov

    for d in open_decisions(db, coop.id):
        try:
            r = gov.vote_result(db, d.proposal_id)
        except NotFound:
            continue
        if r["status"] == "passed":
            d.status, d.outcome = "not_applied", "Co-ops were switched off when the vote ended. Open it again."
        elif r["status"] != "open":
            close_rejected(db, d)
    db.flush()


def withdraw(db: Session, coop: CMCoop, rep: CMMember, decision_id: str) -> CMDecision:
    d = db.get(CMDecision, decision_id)
    if d is None or d.coop_id != coop.id:
        raise NotFound("vote not found")
    if d.group_id != rep.group_id:
        raise Forbidden("only the group that opened a vote can take it back")
    if d.status != "open":
        raise Conflict("this vote has ended")
    d.status, d.outcome = "withdrawn", "Taken back by the group that opened it."
    from agora.modules.governance import api as gov

    gov.cancel_proposal(db, d.proposal_id, f"coopmodel_{d.action}")
    access.tell_reps(db, coop, "vote_withdrawn", "A vote was taken back", {"decision_id": d.id}, {rep.group_id})
    db.flush()
    return d


def views(db: Session, rows: list[CMDecision], user_id: str) -> list[dict[str, Any]]:
    """No running totals while a vote is open (as governance)."""
    from agora.modules.governance.models import GovProposal, GovVote

    ids = [d.proposal_id for d in rows]
    mine = {v.proposal_id: v.choice for v in db.execute(select(GovVote).where(
        GovVote.proposal_id.in_(ids), GovVote.user_id == user_id)).scalars()} if ids else {}
    props = {p.id: p for p in db.execute(select(GovProposal).where(GovProposal.id.in_(ids))).scalars()} if ids else {}
    out = []
    for d in rows:
        p = props.get(d.proposal_id)
        can = d.status == "open" and p is not None and p.status == "open" and user_id in d.voters \
            and user_id in (p.eligible or []) and d.proposal_id not in mine
        t = (p.result or {}) if p is not None and p.status != "open" else {}
        out.append({"id": d.id, "proposal_id": d.proposal_id, "action": d.action, "subject_id": d.subject_id,
                    "title": d.title, "payload": d.payload, "group_id": d.group_id, "status": d.status,
                    "outcome": d.outcome, "closes_at": d.closes_at, "created_at": d.created_at.isoformat(),
                    "my_vote": mine.get(d.proposal_id), "can_vote": can, "needs_every_group": d.action in EVERY_GROUP,
                    "contribution_ids": d.contribution_ids,
                    "tally": {k: t.get(k) for k in ("yes", "no", "abstain", "eligible")} if t else None})
    return out


def check_action(action: str) -> None:
    if action not in ACTIONS:
        raise BadRequest(f"action must be one of {', '.join(ACTIONS)}")
