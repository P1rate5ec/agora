"""Default owners for a new title under a rulebook, and the exit rules."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.groups import member_ids
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.release_gate import FeatureUnavailable

from .models import MemberExit, Rulebook
from .service import STATEMENT, TOTAL, active, split_bps


def record_exit(db: Session, group_id: str, user_id: str) -> MemberExit | None:
    """Keep the exit rule that was in force when this member left (the latest departure counts)."""
    rb = active(db, group_id)
    forget_exit(db, group_id, user_id)
    if rb is None:
        return None
    ex = MemberExit(group_id=group_id, user_id=user_id, rule=(rb.params or {}).get("exit_rule", "keep_existing"),
                    at=utcnow())
    db.add(ex)
    db.flush()
    return ex


def forget_exit(db: Session, group_id: str, user_id: str) -> None:
    db.execute(delete(MemberExit).where(MemberExit.group_id == group_id, MemberExit.user_id == user_id))


def excluded_ids(db: Session, group_id: str) -> set[str]:
    """Leavers under `existing_only`. Someone who is a member again is not excluded."""
    gone = set(db.execute(select(MemberExit.user_id).where(MemberExit.group_id == group_id,
                                                           MemberExit.rule == "existing_only")).scalars())
    return gone - set(member_ids(db, group_id)) if gone else set()


def _human_owner(db: Session, user_id: str, cache: dict[str, str | None]) -> str | None:
    """Who may hold a share for this user's work: the person, or an AI agent's owner. Never an agent, and never an
    account that no longer exists."""
    if user_id not in cache:
        u = db.get(User, user_id)
        if u is not None and u.is_agent:
            u = db.get(User, u.owner_user_id) if u.owner_user_id else None
        cache[user_id] = None if u is None or u.is_agent or u.status == "deleted" else u.id
    return cache[user_id]


def contribution_weights(db: Session, group_id: str, subject_id: str | None, kind_weights: dict | None,
                         notes: list[str]) -> dict[str, int]:
    if not subject_id:
        notes.append("no project chosen, so no logged work was counted")
        return {}
    try:
        from agora.modules.ledger import api as ledger_api

        entries = ledger_api.contributions_for(db, "project", subject_id)
    except (ImportError, FeatureUnavailable):  # any other failure must surface: wrong shares are worse than an error
        notes.append("the contribution ledger is not available")
        return {}
    excluded, kw = excluded_ids(db, group_id), kind_weights or {}
    w: dict[str, int] = {}
    cache: dict[str, str | None] = {}
    disputed = 0
    for e in entries:
        if e.get("group_id") not in (None, group_id) or e.get("status") == "superseded":
            continue
        if e.get("status") == "disputed":
            disputed += 1
            continue
        uid = _human_owner(db, str(e.get("user_id")), cache)
        if uid is None or uid in excluded:
            continue
        w[uid] = w.get(uid, 0) + int(kw.get(e.get("kind"), 1))
    if disputed:
        notes.append(f"disputed work in the contribution ledger that was not counted: {disputed}")
    return {k: v for k, v in w.items() if v > 0}


def compute(db: Session, rb: Rulebook, group_id: str, subject_id: str | None = None) -> dict | None:
    """Owners under `rb` (saved or only proposed). None when the group has nobody who could own."""
    p, notes = rb.params or {}, []
    excluded = excluded_ids(db, group_id)
    cache: dict[str, str | None] = {}
    humans = sorted(u for u in member_ids(db, group_id, humans_only=True)
                    if u not in excluded and _human_owner(db, u, cache))
    equal = {u: 1 for u in humans}
    owners: list[dict] = []
    contributors: list[str] = []

    def people(weights: dict[str, int], total: int, basis: str) -> list[dict]:
        return [{"user_id": u, "share_bps": b, "basis": basis}
                for u, b in sorted(split_bps(weights, total).items()) if b > 0]

    if rb.template == "equal":
        owners = people(equal, TOTAL, "rulebook: equal shares")
    elif rb.template in ("by_contribution", "funder_first"):
        w = contribution_weights(db, group_id, subject_id, p.get("kind_weights"), notes)
        if not w:
            notes.append("no logged work to count, so current members get equal shares")
            w = equal
        funder = p.get("funder_bps", 0) if rb.template == "funder_first" else 0
        if funder:
            owners.append({"user_id": None, "name": p["funder_name"], "share_bps": funder,
                           "basis": "rulebook: funder/employer first"})
        owners += people(w, TOTAL - funder, "rulebook: by contribution")
        if funder == TOTAL:  # nobody holds a share, so name who did the work
            contributors = sorted(w)
    elif rb.template == "lab_owned":
        owners = [{"user_id": None, "name": p["lab_name"], "share_bps": TOTAL, "basis": "rulebook: lab-owned"}]
        contributors = sorted(contribution_weights(db, group_id, subject_id, None, notes)) or humans
    if sum(o["share_bps"] for o in owners) != TOTAL:
        return None
    return {"owners": owners, "contributor_ids": contributors, "rulebook_id": rb.id, "template": rb.template,
            "version": rb.version, "notice": p.get("notice", ""), "notes": notes,
            "objection_until": (utcnow() + timedelta(days=p.get("objection_days", 14))).isoformat(),
            "statement": STATEMENT}


def default_owners(db: Session, group_id: str, subject_id: str | None = None) -> dict | None:
    rb = active(db, group_id)
    return compute(db, rb, group_id, subject_id) if rb else None
