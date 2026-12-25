"""Training rounds: approved by vote, planned at a real location, finished with evidence.

planned -> done                  Agora holds proof from the location, or the co-op has only one group
planned -> reported -> done      nobody but the members can tell: a second group checks the file's fingerprint
reported -> planned              the second group disagrees, or the first takes its result back
planned | reported -> cancelled"""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound

from . import access, calc, location, rules, votes
from .models import CMContribution, CMCoop, CMMember, CMModelVersion, CMRound

OPEN = ("planned", "reported")


def open_round(db: Session, coop_id: str) -> CMRound | None:
    return db.execute(select(CMRound).where(CMRound.coop_id == coop_id, CMRound.status.in_(OPEN))
                      .order_by(CMRound.number)).scalars().first()


def next_number(db: Session, coop_id: str) -> int:
    return (db.execute(select(func.max(CMRound.number)).where(CMRound.coop_id == coop_id)).scalar() or 0) + 1


def make_plan(db: Session, coop: CMCoop, data: list[CMContribution], proposer_id: str, group_id: str,
              ref: str) -> location.RoundPlan:
    return location.RoundPlan(
        coop_id=coop.id, coop_name=coop.name, council_group_id=coop.council_group_id, number=next_number(db, coop.id),
        proposer_id=proposer_id, proposer_group_id=group_id, group_ids=tuple(sorted({c.group_id for c in data})),
        dataset_hashes=tuple(c.sha256 for c in data), base_model=coop.base_model, ref=ref)


def chosen_location(coop: CMCoop, payload: dict[str, Any]) -> dict[str, str]:
    raw = payload.get("location")
    if raw is not None and not isinstance(raw, dict):
        raise BadRequest("bad training location")
    usual = coop.training_location or {}
    loc = {"kind": str((raw or {}).get("kind") or usual.get("kind") or "workspace")}
    same = loc["kind"] == usual.get("kind")
    loc["ref"] = str((raw or {}).get("ref") or (usual.get("ref") if same else "") or "")[:64]
    if loc["kind"] not in location.KINDS:
        raise BadRequest(f"the training location must be one of {', '.join(location.KINDS)}")
    return loc


def check_start(db: Session, coop: CMCoop, rep: CMMember, user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Before a vote is opened: there is data, no other open round, and a place that can really be used."""
    r = open_round(db, coop.id)
    if r is not None:
        raise Conflict(f"round {r.number} is still open: record its result or cancel it first")
    data = votes.live_contributions(db, coop.id)
    if not data:
        raise BadRequest("no checked data to train on yet")
    loc = chosen_location(coop, payload)
    ready = location.readiness(db, loc["kind"], make_plan(db, coop, data, user_id, rep.group_id, loc["ref"]))
    if not ready.ready:
        raise Conflict(ready.reason)
    return {"location": loc}


def options(db: Session, coop: CMCoop, rep_group_id: str, user_id: str) -> list[dict[str, Any]]:
    """Every kind of place with whether this person could propose a round there now, and why not."""
    data = votes.live_contributions(db, coop.id)
    out = []
    for kind in location.KINDS:
        ref = coop.training_location.get("ref", "") if coop.training_location.get("kind") == kind else ""
        r = location.readiness(db, kind, make_plan(db, coop, data, user_id, rep_group_id, ref))
        out.append({"kind": kind, "ready": r.ready, "reason": r.reason, "simulated": r.simulated})
    return out


def h_start_round(db: Session, p: dict[str, Any]) -> dict[str, Any]:
    coop = access.get_coop(db, str(p["payload"].get("coop_id")))
    d = votes.by_proposal(db, p["id"])
    if d is None:
        raise Forbidden("this vote was not opened from the co-op")
    other = open_round(db, coop.id)
    if other is not None:
        raise Conflict(f"round {other.number} is still open")
    if d.group_id not in {m.group_id for m in access.members(db, coop.id)}:
        raise Conflict("the group that proposed this round has left")
    voted = set(d.contribution_ids)  # what the members saw when they voted; anything withdrawn since is out
    data = [c for c in votes.live_contributions(db, coop.id) if c.id in voted]
    if not data:
        raise BadRequest("no checked data is left for this round")
    loc = chosen_location(coop, p["payload"])
    plan = make_plan(db, coop, data, d.proposer_id, d.group_id, loc["ref"])
    ready = location.readiness(db, loc["kind"], plan)
    if not ready.ready:
        raise Conflict(ready.reason)
    done = location.get_location(loc["kind"]).plan(db, plan)
    r = CMRound(coop_id=coop.id, number=plan.number, proposal_id=p["id"], opened_by_group=d.group_id,
                location={**loc, "host_group_id": done.host_group_id, "simulated": done.simulated},
                contribution_ids=[c.id for c in data], weights=votes.units_of(data), changes=[], job_ref=done.ref)
    db.add(r)
    db.flush()
    return {"round_id": r.id, "job_ref": done.ref}


def locked_round(db: Session, user_id: str, round_id: str) -> tuple[CMCoop, CMMember, CMRound]:
    r = db.get(CMRound, round_id)
    if r is None:
        raise NotFound("round not found")
    coop = db.get(CMCoop, r.coop_id)
    if coop is None or not access.seats(db, coop, user_id):
        raise NotFound("round not found")
    coop = access.lock_coop(db, r.coop_id)
    access.require_open(coop)
    rep = access.require_rep(db, coop, user_id)
    r = db.execute(select(CMRound).where(CMRound.id == round_id).execution_options(populate_existing=True)).scalar_one()
    if r.status not in OPEN:
        raise Conflict("this round is already finished" if r.status == "done" else "this round was cancelled")
    return coop, rep, r


def checkers(db: Session, coop: CMCoop, r: CMRound, reporter_group: str) -> set[str]:
    """Groups that may confirm a reported result: others with data in the round, else any other member group."""
    others = {m.group_id for m in access.members(db, coop.id)} - {reporter_group}
    return (others & set(r.weights)) or others


def report(db: Session, user_id: str, round_id: str, model_sha256: str, note: str) -> tuple[CMRound, CMModelVersion | None]:
    coop, rep, r = locked_round(db, user_id, round_id)
    if r.status != "planned":
        raise Conflict("a result is already recorded and waits for another group to check it")
    if rep.group_id not in r.weights:
        raise Forbidden("only a group with data in this round can record its result")
    sha = rules.check_sha(model_sha256)
    _refuse_known(db, coop.id, sha)
    r.reported_sha256, r.reported_by, r.reported_group_id = sha, user_id, rep.group_id
    r.note = rules.clean(note, "the note", 2000)
    proof = location.get_location(r.location.get("kind", "")).verify(db, r.job_ref or "", sha, sorted(r.weights))
    if proof is None and checkers(db, coop, r, rep.group_id):
        if not r.note:
            raise BadRequest("say how and where this model was trained, so the other groups can check it")
        r.status = "reported"
        for m in access.members(db, coop.id):
            if m.group_id in checkers(db, coop, r, rep.group_id) and m.rep_user_id:
                access.notify(db, m.rep_user_id, "coopmodel.check_model", "A trained model needs your check", coop.name,
                              {"coop_id": coop.id, "round_id": r.id})
        db.flush()
        return r, None
    return r, _finish(db, coop, r, proof or {"kind": "single_group"})


def confirm(db: Session, user_id: str, round_id: str, model_sha256: str) -> CMModelVersion:
    """A second group computed the fingerprint of the file it holds. It must be the same one."""
    coop, rep, r = locked_round(db, user_id, round_id)
    if r.status != "reported":
        raise Conflict("no result is waiting to be checked")
    if rep.group_id == r.reported_group_id:
        raise Forbidden("another group must check the result you recorded")
    if rep.group_id not in checkers(db, coop, r, r.reported_group_id or ""):
        raise Forbidden("a group with data in this round must check it")
    if rules.check_sha(model_sha256) != r.reported_sha256:
        raise Conflict("your file is not the one that was recorded: the fingerprints differ. Send the result back instead.")
    return _finish(db, coop, r, {"kind": "second_group", "group_id": rep.group_id})


def reopen(db: Session, user_id: str, round_id: str, reason: str) -> CMRound:
    coop, rep, r = locked_round(db, user_id, round_id)
    if r.status != "reported":
        raise Conflict("no result is waiting to be checked")
    why = rules.clean(reason, "the reason", 500, required=True)
    r.changes = [*r.changes, {"event": "sent_back", "group_id": rep.group_id, "reason": why}]
    r.status, r.reported_sha256, r.reported_by, r.reported_group_id, r.note = "planned", None, None, None, ""
    access.tell_reps(db, coop, "result_sent_back", "A recorded model was sent back", {"round_id": r.id}, {rep.group_id})
    db.flush()
    return r


def cancel(db: Session, user_id: str, round_id: str, reason: str) -> CMRound:
    """By the group that proposed it; by any group once that one has left."""
    coop, rep, r = locked_round(db, user_id, round_id)
    if r.opened_by_group != rep.group_id and r.opened_by_group in {m.group_id for m in access.members(db, coop.id)}:
        raise Forbidden("only the group that proposed this round can cancel it")
    close(db, coop, r, rules.clean(reason, "the reason", 500, required=True))
    return r


def close(db: Session, coop: CMCoop, r: CMRound, why: str) -> None:
    r.status, r.changes = "cancelled", [*r.changes, {"event": "cancelled", "reason": why}]
    access.tell_reps(db, coop, "round_cancelled", f"Training round {r.number} was cancelled", {"round_id": r.id})
    db.flush()


def drop_data(db: Session, coop: CMCoop, gone: list[CMContribution], *, left: bool) -> None:
    """Data was withdrawn. An approved round no longer uses it; a round whose result is already recorded keeps it on
    record (the file was trained with it), unless the group left: then its units no longer count for shares."""
    ids = {c.id for c in gone}
    groups_gone = {c.group_id for c in gone} if left else set()
    for r in db.execute(select(CMRound).where(CMRound.coop_id == coop.id, CMRound.status.in_(OPEN))).scalars():
        hit = [c for c in gone if c.id in set(r.contribution_ids)]
        if not hit:
            continue
        r.changes = [*r.changes, *({"event": "data_withdrawn", "group_id": c.group_id, "name": c.name, "sha256": c.sha256,
                                    "after_training": r.status == "reported"} for c in hit)]
        if r.status == "planned":
            r.contribution_ids = [i for i in r.contribution_ids if i not in ids]
            rest = db.execute(select(CMContribution).where(CMContribution.id.in_(r.contribution_ids))).scalars() \
                if r.contribution_ids else []
            r.weights = votes.units_of(list(rest))
        else:
            r.weights = {g: u for g, u in r.weights.items() if g not in groups_gone}
        if not r.weights:
            close(db, coop, r, "All of its data was withdrawn.")
        else:
            access.tell_reps(db, coop, "round_changed", "Data was taken out of a training round", {"round_id": r.id})
    db.flush()


def _refuse_known(db: Session, coop_id: str, sha: str) -> None:
    if db.execute(select(CMModelVersion.id).where(CMModelVersion.coop_id == coop_id, CMModelVersion.sha256 == sha)).first():
        raise Conflict("this exact file is already recorded as an earlier model version")
    if db.execute(select(CMContribution.id).where(CMContribution.coop_id == coop_id, CMContribution.sha256 == sha)).first():
        raise Conflict("this file is one of the datasets, not a trained model")


def _finish(db: Session, coop: CMCoop, r: CMRound, evidence: dict[str, Any]) -> CMModelVersion:
    _refuse_known(db, coop.id, str(r.reported_sha256))
    shares = calc.ownership_shares(coop.rulebook["ownership_basis"], r.weights)
    v = CMModelVersion(coop_id=coop.id, version=r.number, round_id=r.id, sha256=r.reported_sha256, shares=shares,
                       evidence={**evidence, "simulated": bool(r.location.get("simulated"))},
                       terms={"ownership_basis": coop.rulebook["ownership_basis"]},
                       register_history=[{"event": "created", "shares": shares}])
    r.status = "done"
    db.add(v)
    db.flush()
    access.tell_reps(db, coop, "model_recorded", f"The model from round {r.number} is recorded", {"version_id": v.id})
    return v


def round_views(rows: list[CMRound]) -> list[dict[str, Any]]:
    return [{"id": r.id, "number": r.number, "status": r.status, "location": r.location, "job_ref": r.job_ref,
             "weights": r.weights, "contribution_ids": r.contribution_ids, "changes": r.changes or [],
             "opened_by_group": r.opened_by_group, "reported_sha256": r.reported_sha256,
             "reported_group_id": r.reported_group_id, "note": r.note, "created_at": r.created_at.isoformat()} for r in rows]


