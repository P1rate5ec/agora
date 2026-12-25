"""Co-ops, how groups join them, and what each kind of vote does. Data entries: data.py; rounds: rounds.py; leaving: exits.py;
votes: votes.py; reading: views.py."""
from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group
from agora.core.notify import notify

from . import access, calc, exits, location, rounds, rules, votes
from .access import get_coop, members
from .models import CMCoop, CMInvite, CMLicense, CMMember, CMModelVersion, CMStatement
from .rules import STATEMENT, validate_rulebook

log = logging.getLogger("agora.coopmodel")
MAX_AMOUNT = 2_000_000_000
CURRENCY = re.compile(r"^[A-Z]{3}$")
INVITE_DAYS = 30


def create_coop(db: Session, user_id: str, group_id: str, name: str, purpose: str, base_model: str,
                rulebook: dict[str, Any] | None, loc: dict[str, Any] | None) -> CMCoop:
    groups.require_group_admin(db, group_id, user_id)
    _usable_group(db, group_id)
    rb = validate_rulebook(rulebook)
    loc = loc or {"kind": "workspace", "ref": ""}
    if set(loc) - {"kind", "ref"} or loc.get("kind") not in location.KINDS or not isinstance(loc.get("ref", ""), str):
        raise BadRequest(f"training_location.kind must be one of {', '.join(location.KINDS)}")
    name = rules.clean(name, "the name", 200, required=True)
    purpose, base_model = rules.clean(purpose, "the purpose", 2000), rules.clean(base_model, "the base model", 200)
    rules.limit(db, user_id, "create", 10)
    council = groups.create_group(db, f"{name[:190]} council", user_id, kind="coop",
                                  description="Co-op council: one representative per member group")
    # No admins in a council: nobody may alone remove a representative, change the voting rules or close it.
    seat = groups.membership(db, council.id, user_id)
    if seat is not None:
        seat.role = "member"
    coop = CMCoop(name=name, purpose=purpose, base_model=base_model, council_group_id=council.id, created_by=user_id,
                  rulebook=rb, training_location={"kind": loc["kind"], "ref": loc.get("ref", "")[:64]})
    db.add(coop)
    db.flush()
    db.add(CMMember(coop_id=coop.id, group_id=group_id, rep_user_id=user_id, status="active", agreed_version=1))
    db.flush()
    return coop


def _usable_group(db: Session, group_id: str) -> None:
    g = db.get(Group, group_id)
    if g is None or g.status == "archived":
        raise Conflict("this group is closed")
    if g.kind != "study":  # another co-op's council, an interview, a paper room ... holds no data of its own
        raise BadRequest("only an ordinary group can be a member of a co-op")


# ---- invites and applications
def invite(db: Session, user_id: str, coop_id: str, target_id: str) -> CMInvite:
    access.require_view(db, get_coop(db, coop_id), user_id)
    coop = access.lock_coop(db, coop_id)
    access.require_rep(db, coop, user_id)
    access.require_open(coop)
    from agora.modules.moderation import api as moderation
    from agora.modules.requests import api as requests

    known = requests.are_connected(db, user_id, target_id) or moderation.share_group(db, user_id, target_id)
    if target_id == user_id or not known or not moderation.may_reach(db, user_id, target_id):
        raise Forbidden("you can invite people you are connected to or share a group with")
    rules.limit(db, user_id, "invite", 20)
    i = db.execute(select(CMInvite).where(CMInvite.coop_id == coop.id, CMInvite.user_id == target_id)).scalar_one_or_none()
    if i is not None and i.status == "pending" and exits.aware(i.expires_at) > utcnow():
        raise Conflict("this person already has an invitation")
    if i is None:
        i = CMInvite(coop_id=coop.id, user_id=target_id, invited_by=user_id, expires_at=utcnow())
        db.add(i)
    i.invited_by, i.status, i.expires_at = user_id, "pending", utcnow() + timedelta(days=INVITE_DAYS)
    db.flush()
    notify(db, target_id, "coopmodel.invited", "You are invited to look at a model co-op", coop.name, {"coop_id": coop.id})
    return i


def end_invite(db: Session, user_id: str, invite_id: str) -> CMInvite:
    """The invited person declines, or a representative takes the invitation back."""
    i = db.get(CMInvite, invite_id)
    coop = db.get(CMCoop, i.coop_id) if i else None
    if i is None or coop is None or (i.user_id != user_id and not access.seats(db, coop, user_id)):
        raise NotFound("invitation not found")
    if i.user_id != user_id:
        access.require_rep(db, coop, user_id)
    access.lock_coop(db, coop.id)
    if i.status != "pending":
        raise Conflict("this invitation is already answered")
    i.status = "declined" if i.user_id == user_id else "withdrawn"
    db.flush()
    return i


def _blocked_with_a_rep(db: Session, coop: CMCoop, user_id: str) -> bool:
    from agora.modules.moderation import api as moderation

    blocked = moderation.blocked_ids(db, user_id)
    return any(m.rep_user_id in blocked for m in members(db, coop.id))


def apply(db: Session, user_id: str, coop_id: str, group_id: str, rulebook_version: int | None = None) -> CMMember:
    groups.require_group_admin(db, group_id, user_id)
    coop = access.lock_coop(db, coop_id)
    # A block either way answers like a co-op that does not exist: it must not tell anyone they are blocked.
    if _blocked_with_a_rep(db, coop, user_id):
        raise NotFound(access.MISSING)
    access.require_open(coop)
    _usable_group(db, group_id)
    if rulebook_version is not None and rulebook_version != coop.rulebook_version:
        raise Conflict("the rulebook changed since you read it; read it again")
    if any(m.rep_user_id == user_id for m in members(db, coop.id)):
        raise Conflict("you already represent another group in this co-op; someone else must apply for this one")
    m = db.execute(select(CMMember).where(CMMember.coop_id == coop.id, CMMember.group_id == group_id)).scalar_one_or_none()
    if m is not None and m.status in ("pending", "active"):
        raise Conflict("already applied or a member")
    rules.limit(db, user_id, "apply", 10)
    if m is None:
        m = CMMember(coop_id=coop.id, group_id=group_id)
        db.add(m)
    m.rep_user_id, m.status, m.agreed_version, m.left_at = user_id, "pending", coop.rulebook_version, None
    i = db.execute(select(CMInvite).where(CMInvite.coop_id == coop.id, CMInvite.user_id == user_id)).scalar_one_or_none()
    if i is not None and i.status == "pending":
        i.status = "used"
    db.flush()
    access.tell_reps(db, coop, "application", "A group applied to join your co-op", {"member_id": m.id})
    return m


def withdraw_application(db: Session, user_id: str, member_id: str) -> CMMember:
    m = db.get(CMMember, member_id)
    if m is None or not groups.is_member(db, m.group_id, user_id):
        raise NotFound("application not found")
    groups.require_group_admin(db, m.group_id, user_id)
    access.lock_coop(db, m.coop_id)
    if m.status != "pending":
        raise Conflict("this application is already decided")
    m.status = "withdrawn"
    db.flush()
    return m


# ---- opening a vote
def _version(db: Session, coop: CMCoop, version_id: Any, status: str, why: str) -> CMModelVersion:
    v = db.get(CMModelVersion, str(version_id))
    if v is None or v.coop_id != coop.id or v.status != status:
        raise BadRequest(why)
    return v


def _pending(db: Session, coop: CMCoop, member_id: Any) -> CMMember:
    m = db.get(CMMember, str(member_id))
    if m is None or m.coop_id != coop.id or m.status != "pending":
        raise BadRequest("no such pending application")
    return m


def _checked(db: Session, coop: CMCoop, rep: CMMember, user_id: str, action: str,
             p: dict[str, Any]) -> tuple[str, dict[str, Any], str]:
    """(subject id, frozen payload, default title). Everything wrong is said now, not after a three-day vote."""
    if action == "admit_member":
        m = _pending(db, coop, p.get("member_id"))
        name = access.group_names(db, {m.group_id}).get(m.group_id, "a group")
        return m.id, {"member_id": m.id}, f"Admit {name}"
    if action == "start_round":
        return "", rounds.check_start(db, coop, rep, user_id, p), f"Start training round {rounds.next_number(db, coop.id)}"
    if action == "release_model":
        v = _version(db, coop, p.get("version_id"), "trained", "no such unreleased model version")
        return v.id, {"version_id": v.id}, f"Release model version {v.version}"
    if action == "license_outsider":
        v = _version(db, coop, p.get("version_id"), "released", "only released versions can be licensed")
        who = rules.clean(p.get("licensee", ""), "who gets the licence", 300, required=True)
        terms = rules.clean(p.get("terms", ""), "the terms", 4000, required=True)
        return v.id, {"version_id": v.id, "licensee": who, "terms": terms}, f"License version {v.version} to {who}"[:300]
    if action == "end_license":
        lic = db.get(CMLicense, str(p.get("license_id")))
        if lic is None or lic.coop_id != coop.id or lic.ended:
            raise BadRequest("no such running licence")
        return lic.id, {"license_id": lic.id}, f"End the licence of {lic.licensee}"[:300]
    if action == "distribute_revenue":
        v = _version(db, coop, p.get("version_id"), "released", "revenue is distributed for released versions only")
        amount, currency = p.get("amount_minor"), str(p.get("currency") or "USD").upper()
        if isinstance(amount, bool) or not isinstance(amount, int) or not 1 <= amount <= MAX_AMOUNT:
            raise BadRequest(f"amount_minor must be a whole number from 1 to {MAX_AMOUNT}")
        if not CURRENCY.match(currency):
            raise BadRequest("currency must be a three-letter code")
        period = rules.clean(p.get("period", ""), "the period", 64)
        return v.id, {"version_id": v.id, "amount_minor": amount, "currency": currency, "period": period}, \
            f"Split income of version {v.version}" + (f" for {period}" if period else "")
    if action == "change_rulebook":
        change = p.get("rulebook") if isinstance(p.get("rulebook"), dict) else {}
        new = validate_rulebook(rules.merged(coop.rulebook, change))  # what is not mentioned stays as it is
        if new == coop.rulebook:
            raise BadRequest("nothing in the rulebook would change")
        return "", {"rulebook": new, "from_version": coop.rulebook_version}, "Change the rulebook"
    return "", {}, "Close the co-op"


def propose(db: Session, user_id: str, coop_id: str, action: str, payload: dict[str, Any], title: str = "") -> dict[str, Any]:
    access.require_view(db, get_coop(db, coop_id), user_id)
    coop = exits.settle(db, access.lock_coop(db, coop_id))
    rep = access.require_rep(db, coop, user_id)
    votes.check_action(action)
    access.require_open(coop)
    subject, frozen, usual = _checked(db, coop, rep, user_id, action, payload)
    title = rules.clean(title, "the title", 300) or usual
    return votes.open_vote(db, coop, rep, user_id, action, subject, frozen, title)


# ---- what a passed vote does (governance calls these through votes.counted)
def _coop_for(db: Session, p: dict[str, Any]) -> CMCoop:
    coop = get_coop(db, str(p["payload"].get("coop_id")))
    if p["group_id"] != coop.council_group_id:  # a vote in some other group can never act on this co-op
        raise Forbidden("proposal did not come from this co-op's council")
    return coop


def h_admit_member(db: Session, p: dict[str, Any]) -> dict[str, Any]:
    coop = _coop_for(db, p)
    m = _pending(db, coop, p["payload"].get("member_id"))
    g = db.get(Group, m.group_id)  # `apply` refuses a group that does not exist, and groups are never deleted
    if g is not None:
        gm = groups.membership(db, m.group_id, m.rep_user_id)
        if g.status == "archived" or gm is None or gm.role != "admin":
            raise Conflict("the person who applied no longer runs that group")
    if m.agreed_version is not None and m.agreed_version != coop.rulebook_version:
        raise Conflict("the rulebook changed since this group applied; it has to apply again")
    from agora.modules.groups import api as gapi

    m.status = "active"  # undone with the rest when the representative may not join (a savepoint)
    gapi.admit(db, coop.council_group_id, m.rep_user_id, via="request", by_user_id=p["proposer_id"])
    notify(db, m.rep_user_id, "coopmodel.admitted", "Your group is now a member of the co-op", coop.name, {"coop_id": coop.id})
    events.publish(db, "coopmodel.member_admitted", {"coop_id": coop.id, "group_id": m.group_id})
    return {"admitted_group": m.group_id}


def h_release_model(db: Session, p: dict[str, Any]) -> dict[str, Any]:
    coop = _coop_for(db, p)
    v = _version(db, coop, p["payload"].get("version_id"), "trained", "no such unreleased model version")
    rb = coop.rulebook
    v.status, v.licence = "released", rb["licence"]
    # Frozen: a later rulebook change binds only those who voted for it, not a group that left and kept its share.
    v.terms = {**(v.terms or {}), "licence": rb["licence"], "licence_text": rb.get("licence_text", ""), "reserve_bps": rb["revenue_split_bps"]["reserve"]}
    db.flush()
    register_version(db, coop, v, p["proposer_id"])
    events.publish(db, "coopmodel.released", {"coop_id": coop.id, "version_id": v.id})
    return {"version_id": v.id, "ip_record_id": v.ip_record_id}


def register_version(db: Session, coop: CMCoop, v: CMModelVersion, owner_id: str) -> bool:
    """Record the release in the IP registry, visible to the council. A release stands without it; `ip_record_id` stays
    empty and a representative can try again (POST /versions/{id}/register)."""
    reps = {m.group_id: m.rep_user_id for m in members(db, coop.id, None)}
    names = access.group_names(db, set(v.shares))
    contributors = [{"user_id": reps.get(g) or None, "name": names.get(g, "a former member group"),
                     "roles": [f"co-owner {bps} bps"]} for g, bps in sorted(v.shares.items())]
    lic = v.terms.get("licence", "custom")
    meta: dict[str, Any] = {"description": f"Co-op model {coop.name} v{v.version}. {STATEMENT}", "visibility": "group",
                            "group_id": coop.council_group_id, "ownership_shares_bps": v.shares}
    if lic not in rules.OPEN_LICENCES:
        lic, meta["license_text"] = "custom", v.terms.get("licence_text") or "See co-op rulebook"
    try:
        with db.begin_nested():
            from agora.modules.ipregistry import api as ipr

            v.ip_record_id = ipr.register(db, owner_id, "result", f"{coop.name} v{v.version}", v.sha256, lic, contributors, meta)["id"]
            db.flush()
    except Exception as exc:  # noqa: BLE001 - optional module; shown as "not in the registry", with a retry
        log.warning("release not recorded in the IP registry (%s)", type(exc).__name__)
        v.ip_record_id = None
        return False
    return True


def retry_register(db: Session, user_id: str, version_id: str) -> CMModelVersion:
    v = db.get(CMModelVersion, version_id)
    coop = db.get(CMCoop, v.coop_id) if v else None
    if v is None or coop is None or not access.seats(db, coop, user_id):
        raise NotFound("model version not found")
    coop = access.lock_coop(db, v.coop_id)
    access.require_rep(db, coop, user_id)
    if v.status != "released" or v.ip_record_id:
        raise Conflict("only a released version that is not in the registry yet")
    if not register_version(db, coop, v, user_id):
        raise Conflict("the IP registry is not available right now")
    return v


def h_license_outsider(db: Session, p: dict[str, Any]) -> dict[str, Any]:
    coop, pl = _coop_for(db, p), p["payload"]
    v = _version(db, coop, pl.get("version_id"), "released", "only released versions can be licensed")
    lic = CMLicense(coop_id=coop.id, version_id=v.id, licensee=str(pl.get("licensee", ""))[:300],
                    terms=str(pl.get("terms", ""))[:4000], proposal_id=p["id"])
    db.add(lic)
    db.flush()
    return {"license_id": lic.id}


def h_end_license(db: Session, p: dict[str, Any]) -> dict[str, Any]:
    coop = _coop_for(db, p)
    lic = db.get(CMLicense, str(p["payload"].get("license_id")))
    if lic is None or lic.coop_id != coop.id or lic.ended:
        raise BadRequest("no such running licence")
    lic.ended = True
    return {"license_id": lic.id}


def split(coop: CMCoop, v: CMModelVersion, amount_minor: int) -> tuple[int, list[dict]]:
    """(reserve, lines) under the terms frozen at release; they add up to the amount exactly."""
    reserve = v.terms.get("reserve_bps") if v.terms else None
    try:
        return calc.revenue_lines(amount_minor, coop.rulebook["revenue_split_bps"]["reserve"] if reserve is None else reserve, v.shares)
    except ValueError as exc:
        raise BadRequest(str(exc)) from exc


def h_distribute_revenue(db: Session, p: dict[str, Any]) -> dict[str, Any]:
    coop, pl = _coop_for(db, p), p["payload"]
    v = _version(db, coop, pl.get("version_id"), "released", "revenue is distributed for released versions only")
    amount = int(pl.get("amount_minor", 0))
    reserve, lines = split(coop, v, amount)
    s = CMStatement(coop_id=coop.id, version_id=v.id, period=str(pl.get("period", "")), amount_minor=amount, lines=lines,
                    currency=str(pl.get("currency", "USD")), reserve_minor=reserve, proposal_id=p["id"])
    db.add(s)
    db.flush()
    return {"statement_id": s.id, "note": "statement only; pay out via payments/escrow sandbox"}


def h_change_rulebook(db: Session, p: dict[str, Any]) -> dict[str, Any]:
    coop = _coop_for(db, p)
    if p["payload"].get("from_version") != coop.rulebook_version:
        raise Conflict("the rulebook changed while this vote was open")
    coop.rulebook, coop.rulebook_version = validate_rulebook(p["payload"]["rulebook"]), coop.rulebook_version + 1
    for m in members(db, coop.id):
        m.agreed_version = coop.rulebook_version  # each of them voted yes
    for m in members(db, coop.id, "pending"):
        notify(db, m.rep_user_id, "coopmodel.rules_changed", "The rulebook changed: read it and apply again", coop.name,
               {"coop_id": coop.id})
        m.status = "withdrawn"
    db.flush()
    return {"rulebook_version": coop.rulebook_version}
