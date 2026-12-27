"""If We Vanish: material is deposited encrypted and reaches the named recipients only if the depositor vanishes.

This file: making and changing a deposit, checking in, cancelling, leaving. watch.py holds the clock (reminders,
missed check-ins, the challenge window), release.py what happens after a trigger, material.py the key protection,
people.py who is who. No money is held.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow

from . import material, people
from .common import aware, check_text, emit, locked, record, seal, tell
from .material import Protection
from .models import IwvBeneficiary, IwvDeposit, IwvVersion

MIN_DAYS, MAX_HEARTBEAT, MAX_CHALLENGE = 7, 365, 90
CANCEL_AFTER = timedelta(days=7)
MAX_DEPOSITS, MAX_RECIPIENTS = 20, 50
LIVE = ("active", "release_pending", "releasable")


def _check_days(heartbeat_days: int, challenge_days: int) -> None:
    if not MIN_DAYS <= heartbeat_days <= MAX_HEARTBEAT:
        raise BadRequest(f"the check-in period must be {MIN_DAYS} to {MAX_HEARTBEAT} days")
    if not MIN_DAYS <= challenge_days <= MAX_CHALLENGE:
        raise BadRequest(f"the waiting period must be {MIN_DAYS} to {MAX_CHALLENGE} days")


def _earlier(db: Session, company_id: str, client_ref: str | None) -> IwvDeposit | None:
    if not client_ref:
        return None
    return db.execute(select(IwvDeposit).where(IwvDeposit.company_id == company_id,
                                               IwvDeposit.client_ref == client_ref)).scalar_one_or_none()


def create_deposit(db: Session, company_id: str, title: str, artifact_sha256: str, protection: Protection,
                   release_agents: list[str], k: int, *, ciphertext_location: dict | None = None,
                   ciphertext_b64: str | None = None, group_id: str | None = None, arbiter_id: str | None = None,
                   heartbeat_days: int = 30, challenge_days: int = 14,
                   recipients: list[dict] | None = None, client_ref: str | None = None) -> IwvDeposit:
    if (again := _earlier(db, company_id, client_ref)) is not None:
        return again
    title = title.strip()
    if not title:
        raise BadRequest("give the deposit a title")
    check_text(title)
    if group_id:
        m = groups.membership(db, group_id, company_id)
        if m is None:
            raise NotFound("group not found")
        if m.role != "admin":
            raise Forbidden("only a group admin can make a deposit for the group")
    agents = material.check_agents(release_agents, k)
    recipients = recipients or []
    wanted = [str(r["user_id"]) for r in recipients]
    if len(set(wanted)) != len(wanted) or len(wanted) > MAX_RECIPIENTS:
        raise BadRequest(f"name each recipient once, {MAX_RECIPIENTS} at most")
    people.check_independent(db, group_id, company_id, agents, arbiter_id, wanted, k)
    if company_id in wanted:
        raise BadRequest("the depositor cannot be a recipient")
    people.check_nameable(db, company_id, [*agents, *wanted, arbiter_id or ""])
    _check_days(heartbeat_days, challenge_days)
    n = db.execute(select(func.count()).select_from(IwvDeposit).where(IwvDeposit.company_id == company_id,
                                                                      IwvDeposit.state.in_(LIVE))).scalar_one()
    if n >= MAX_DEPOSITS:
        raise Conflict(f"you already keep {MAX_DEPOSITS} deposits; cancel one first")
    d = IwvDeposit(company_id=company_id, group_id=group_id, client_ref=client_ref, title=title[:200],
                   artifact_sha256="", arbiter_id=arbiter_id or None, heartbeat_days=heartbeat_days,
                   challenge_days=challenge_days, last_heartbeat_at=utcnow(), version=1, k=k, state="active",
                   history=[], notices=[], trigger={}, health="ok")
    material.set_material(d, artifact_sha256, ciphertext_b64, ciphertext_location)
    material.check_protection(db, agents, protection)
    try:
        with db.begin_nested():
            db.add(d)
            db.flush()
    except IntegrityError:  # the same form sent twice at once: the first one wins
        if (again := _earlier(db, company_id, client_ref)) is not None:
            return again
        raise
    _stamp_version(db, d, company_id, "initial deposit")
    material.protect(db, d, company_id, agents, k, protection)
    record(d, "deposited", company_id, version=1)
    for r in recipients:
        _set_recipient(db, d, company_id, str(r["user_id"]), str(r.get("licence_ref") or ""), r.get("active_until"))
    db.flush()
    _tell_named(db, d, agents=agents, recipients=wanted, arbiter=arbiter_id)
    tell(db, d, set(people.keeper_ids(db, d)) - {company_id}, "A deposit was made for your group",
         f"{d.title}: check in at least every {d.heartbeat_days} days, or its release process starts.")
    d.health = people.health(db, d)["level"]
    emit(db, d, "deposited")
    return d


def _stamp_version(db: Session, d: IwvDeposit, by: str, note: str) -> None:
    d.artifact_seal_id = seal().seal_hash(db, by, d.artifact_sha256, "ifwevanish_artifact",
                                          {"deposit_id": d.id, "version": d.version})["seal_id"]
    db.add(IwvVersion(deposit_id=d.id, version=d.version, sha256=d.artifact_sha256, seal_id=d.artifact_seal_id,
                      note=note[:500]))
    db.flush()


def _tell_named(db: Session, d: IwvDeposit, agents: list[str] | None = None, recipients: list[str] | None = None,
                arbiter: str | None = None) -> None:
    tell(db, d, agents or [], "You were named a release agent for a sealed deposit",
         f"{d.title}: open it to accept or step down.")
    tell(db, d, recipients or [], "You were named to receive a sealed deposit",
         f"{d.title}: you receive it only if the depositor stops responding.")
    tell(db, d, [arbiter] if arbiter else [], "You were named the arbiter of a sealed deposit", d.title)


def _changeable(d: IwvDeposit) -> None:
    if d.state in ("release_pending", "releasable"):
        raise Conflict("a release process is open: answer it first, nothing else can change meanwhile")
    if d.state != "active":
        raise Conflict(f"this deposit is {d.state}")


def _tell_keepers(db: Session, d: IwvDeposit, actor_id: str, title: str, body: str = "") -> None:
    """One admin alone can change a group's deposit, so everyone else in the group always hears about it."""
    tell(db, d, set(people.keeper_ids(db, d)) - {actor_id}, title, body)


# ---- checking in ----------------------------------------------------------------------------------------------
def heartbeat(db: Session, deposit_id: str, user_id: str, note: str = "") -> IwvDeposit:
    """ "We are still here": any human member of the group (or the depositor). It stops a missed-check-in or
    closed-down process at any point before the release itself; a breach is for the arbiter to withdraw."""
    d = locked(db, deposit_id)
    people.require_role(db, d, user_id, ("company", "member"), "only the depositor's own people can check in")
    if d.state not in LIVE:
        raise Conflict(f"this deposit is {d.state}")
    check_text(note)
    still_here(db, d, user_id, note)
    return d


def still_here(db: Session, d: IwvDeposit, user_id: str, note: str = "") -> None:
    d.last_heartbeat_at = utcnow()
    if d.state == "active":
        d.notices, d.warned_at = [], None
    elif (d.trigger or {}).get("kind") != "breach":
        kind, by = d.trigger.get("kind"), d.trigger.get("by")
        record(d, "challenge_upheld", user_id, trigger=kind)
        back_to_active(db, d)
        named = {a.user_id for a in people.agents_of(db, d.id)} | {b.user_id for b in people.recipients_of(db, d)}
        tell(db, d, (named | {by}) - {None}, "The depositor is still here: the release process stopped")
        _tell_keepers(db, d, user_id, "Your group answered: the release process stopped")
        emit(db, d, "challenge_upheld")
    record(d, "heartbeat", user_id, version=d.version, **({"note": note[:500]} if note.strip() else {}))
    db.flush()


def back_to_active(db: Session, d: IwvDeposit) -> None:
    d.state, d.trigger, d.challenge_until = "active", {}, None
    d.notices, d.warned_at = [], None
    material.clear_release(db, d)


# ---- changing a deposit ---------------------------------------------------------------------------------------
def _open_for_change(db: Session, deposit_id: str, user_id: str) -> IwvDeposit:
    d = locked(db, deposit_id)
    people.require_company(db, d, user_id)
    _changeable(d)
    return d


def _new_agents(db: Session, d: IwvDeposit, actor_id: str, agents: list[str], k: int) -> tuple[list[str], list[str]]:
    """(agents, newly named). Only newly named people must be connected with the person naming them."""
    ids = material.check_agents(agents, k)
    before = {a.user_id for a in people.agents_of(db, d.id)}
    fresh = [u for u in ids if u not in before]
    people.check_nameable(db, actor_id, fresh)
    people.check_independent(db, d.group_id, d.company_id, ids, d.arbiter_id,
                             [b.user_id for b in people.recipients_of(db, d)], k)
    return ids, fresh


def set_agents(db: Session, deposit_id: str, user_id: str, agents: list[str], k: int,
               protection: Protection | None = None) -> IwvDeposit:
    """Replace release agents. Threshold: the depositor's browser splits the same key again for the new set. Server:
    Agora keeps the sealed key and only the names change."""
    d = _open_for_change(db, deposit_id, user_id)
    ids, fresh = _new_agents(db, d, user_id, agents, k)
    dropped = {a.user_id for a in people.agents_of(db, d.id)} - set(ids)
    if d.mode == "threshold":
        if protection is None or protection.mode != "threshold":
            raise BadRequest("new key pieces are needed for these release agents")
    else:
        if protection is not None:
            raise BadRequest("this deposit's key is held by Agora: to split it, upload a new version")
        protection = material.same_server_key(db, d, user_id)
    material.protect(db, d, user_id, ids, k, protection)
    record(d, "agents_changed", user_id, k=k, n=len(ids))
    _tell_named(db, d, agents=fresh)
    tell(db, d, dropped, "You are no longer a release agent for this deposit")
    _tell_keepers(db, d, user_id, "The release agents of your group's deposit changed")
    d.health = people.health(db, d)["level"]
    return d


def new_version(db: Session, deposit_id: str, user_id: str, artifact_sha256: str, protection: Protection,
                agents: list[str], k: int, ciphertext_location: dict | None = None,
                ciphertext_b64: str | None = None, note: str = "") -> IwvDeposit:
    """Replace the material. The old key is destroyed, so the old encrypted copy can no longer be released."""
    d = _open_for_change(db, deposit_id, user_id)
    check_text(note)
    ids, fresh = _new_agents(db, d, user_id, agents, k)
    dropped = {a.user_id for a in people.agents_of(db, d.id)} - set(ids)
    if material.check_sha(artifact_sha256) == d.artifact_sha256:
        raise Conflict("this is already the deposited version")
    material.check_protection(db, ids, protection)
    material.set_material(d, artifact_sha256, ciphertext_b64, ciphertext_location)
    material.wipe_key(db, d)
    d.version += 1
    _stamp_version(db, d, user_id, note)
    material.protect(db, d, user_id, ids, k, protection)
    record(d, "new_version", user_id, version=d.version)
    still_here(db, d, user_id)
    _tell_named(db, d, agents=fresh)
    tell(db, d, dropped, "You are no longer a release agent for this deposit")
    tell(db, d, [b.user_id for b in people.recipients_of(db, d)], "A sealed deposit you are named on has a new version")
    _tell_keepers(db, d, user_id, "Your group's deposit was replaced with a new version")
    d.health = people.health(db, d)["level"]
    return d


def update_settings(db: Session, deposit_id: str, user_id: str, title: str | None = None,
                    heartbeat_days: int | None = None, challenge_days: int | None = None,
                    arbiter_id: str | None = None) -> IwvDeposit:
    """`arbiter_id`: None leaves it, "" removes it."""
    d = _open_for_change(db, deposit_id, user_id)
    if title is not None and title.strip():
        check_text(title)
        d.title = title.strip()[:200]
    hb = d.heartbeat_days if heartbeat_days is None else heartbeat_days
    ch = d.challenge_days if challenge_days is None else challenge_days
    if (hb, ch) != (d.heartbeat_days, d.challenge_days):
        _check_days(hb, ch)
        d.heartbeat_days, d.challenge_days = hb, ch
        d.notices, d.warned_at = [], None
    if arbiter_id is not None and arbiter_id != (d.arbiter_id or ""):
        old = d.arbiter_id
        if arbiter_id:
            people.check_nameable(db, user_id, [arbiter_id])
            people.check_independent(db, d.group_id, d.company_id, [], arbiter_id, [], 1)
        d.arbiter_id = arbiter_id or None
        _tell_named(db, d, arbiter=d.arbiter_id)
        tell(db, d, [old] if old else [], "You are no longer the arbiter of this deposit")
    record(d, "settings_changed", user_id, heartbeat_days=d.heartbeat_days, challenge_days=d.challenge_days)
    _tell_keepers(db, d, user_id, "The settings of your group's deposit changed",
                  f"{d.title}: check in every {d.heartbeat_days} days; {d.challenge_days} days to answer.")
    db.flush()
    return d


# ---- recipients -----------------------------------------------------------------------------------------------
def _set_recipient(db: Session, d: IwvDeposit, by: str, user_id: str, licence_ref: str,
                   active_until: datetime | None) -> IwvBeneficiary:
    check_text(licence_ref)
    b = db.execute(select(IwvBeneficiary).where(IwvBeneficiary.deposit_id == d.id,
                                                IwvBeneficiary.user_id == user_id)).scalar_one_or_none()
    if b is None:
        b = IwvBeneficiary(deposit_id=d.id, user_id=user_id)
        db.add(b)
    b.licence_ref, b.active_until, b.active = licence_ref[:200], aware(active_until), True
    db.flush()
    record(d, "beneficiary_set", by, user_id=user_id)
    return b


def add_beneficiary(db: Session, deposit_id: str, actor_id: str, user_id: str, licence_ref: str = "",
                    active_until: datetime | None = None) -> IwvBeneficiary:
    d = _open_for_change(db, deposit_id, actor_id)
    rows = {b.user_id: b for b in people.beneficiary_rows(db, d.id)}
    current = rows.get(user_id)
    is_new = current is None or not current.active
    if is_new:
        if sum(1 for b in rows.values() if b.active) >= MAX_RECIPIENTS:
            raise Conflict(f"{MAX_RECIPIENTS} recipients at most")
        if user_id == actor_id or user_id in people.keeper_ids(db, d):
            raise BadRequest("the depositor's own people cannot be recipients")
        people.check_nameable(db, actor_id, [user_id])
        agents = [a.user_id for a in people.agents_of(db, d.id)]
        people.check_independent(db, d.group_id, d.company_id, agents, d.arbiter_id,
                                 [*(u for u, b in rows.items() if b.active), user_id], d.k)
    b = _set_recipient(db, d, actor_id, user_id, licence_ref, active_until)
    if is_new:
        _tell_named(db, d, recipients=[user_id])
        _tell_keepers(db, d, actor_id, "A recipient was added to your group's deposit")
    d.health = people.health(db, d)["level"]
    return b


def end_licence(db: Session, deposit_id: str, actor_id: str, user_id: str) -> IwvDeposit:
    d = _open_for_change(db, deposit_id, actor_id)
    b = next((b for b in people.beneficiary_rows(db, d.id) if b.user_id == user_id and b.active), None)
    if b is None:
        raise NotFound("recipient not found")
    b.active = False
    record(d, "licence_ended", actor_id, user_id=user_id)
    tell(db, d, [user_id], "You are no longer a recipient of a sealed deposit")
    _tell_keepers(db, d, actor_id, "A recipient was removed from your group's deposit")
    db.flush()
    d.health = people.health(db, d)["level"]
    return d


# ---- cancelling, accepting, leaving -----------------------------------------------------------------------------
def request_cancel(db: Session, deposit_id: str, user_id: str) -> IwvDeposit:
    """Cancelling takes effect after a week, so one admin cannot quietly take a deposit away from everyone."""
    d = _open_for_change(db, deposit_id, user_id)
    if d.cancel_at is None:
        d.cancel_at = utcnow() + CANCEL_AFTER
        record(d, "cancel_requested", user_id)
        named = [a.user_id for a in people.agents_of(db, d.id)] + [b.user_id for b in people.recipients_of(db, d)]
        tell(db, d, named, "A sealed deposit you are named on will be cancelled in 7 days")
        _tell_keepers(db, d, user_id, "Your group's deposit will be cancelled in 7 days",
                      f"{d.title}: any group admin can stop this until then.")
        db.flush()
    return d


def undo_cancel(db: Session, deposit_id: str, user_id: str) -> IwvDeposit:
    d = _open_for_change(db, deposit_id, user_id)
    if d.cancel_at is not None:
        d.cancel_at = None
        record(d, "cancel_stopped", user_id)
        named = [a.user_id for a in people.agents_of(db, d.id)] + [b.user_id for b in people.recipients_of(db, d)]
        tell(db, d, named, "A sealed deposit you are named on is staying after all")
        _tell_keepers(db, d, user_id, "The cancellation of your group's deposit was stopped")
        db.flush()
    return d


def accept_role(db: Session, deposit_id: str, user_id: str) -> IwvDeposit:
    d = locked(db, deposit_id)
    people.require_role(db, d, user_id, ("agent",), "only a named release agent can accept")
    if d.state not in LIVE:
        raise Conflict(f"this deposit is {d.state}")
    a = people.agent_row(db, d.id, user_id)
    if a is not None and not a.accepted:
        a.accepted = True
        record(d, "agent_accepted", user_id)
        tell(db, d, people.keeper_ids(db, d, admins_only=True), "A release agent accepted")
        db.flush()
        d.health = people.health(db, d)["level"]
    return d


def leave(db: Session, deposit_id: str, user_id: str, role: str) -> None:
    """A release agent, recipient or arbiter takes their name off. Always allowed; the depositor is told at once."""
    d = locked(db, deposit_id)
    people.require_role(db, d, user_id, (role,), "you do not have this part in the deposit")
    if d.state not in LIVE:
        raise Conflict(f"this deposit is {d.state}")
    take_off(db, d, user_id, role)
    record(d, f"{role}_left", user_id)
    word = {"agent": "A release agent stepped down", "arbiter": "The arbiter stepped down",
            "beneficiary": "A recipient took their name off"}[role]
    h = people.health(db, d)
    d.health = h["level"]
    tell(db, d, people.keeper_ids(db, d, admins_only=True), word,
         f"{d.title}: it cannot be released as it is now. Name someone else." if h["level"] == "broken" else d.title)


def take_off(db: Session, d: IwvDeposit, user_id: str, role: str) -> None:
    from .release import drop_agent, drop_recipient

    if role == "agent":
        drop_agent(db, d, user_id)
    elif role == "beneficiary":
        drop_recipient(db, d, user_id)
    elif d.arbiter_id == user_id:
        d.arbiter_id = None
        if d.state != "active" and (d.trigger or {}).get("kind") == "breach":
            back_to_active(db, d)  # nobody is left who could withdraw or stand by the breach
    db.flush()
