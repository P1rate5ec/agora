"""What a member does on the Seals page: seal, list, share by rule, approve, check in, erase.

Seals made by other modules (origin "system") are listed for their owner but managed where they were made: their
approvals and stored content are not reachable here, so nobody can step around that module's own rules.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import Text, cast, delete, func, or_, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import new_id, utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import policy, service
from .models import Seal, SealPerson

MEMBER_KINDS = ("idea", "document", "dataset", "code", "result", "message", "generic")
MAX_STORED = 100  # stored (server-encrypted) seals per member
MAX_PAYLOAD = 700_000  # bytes; the request limit is 1 MiB and base64 adds a third
MAX_META = 4096


def _reachable_pair(db: Session, a: str, b: str) -> bool:
    """`a` may name `b` in a release rule: same group or connected, and no block (or other contact bar) between them."""
    from agora.modules.moderation import api as moderation
    from agora.modules.requests import api as requests

    if not moderation.may_reach(db, a, b):
        return False
    return requests.are_connected(db, a, b) or bool({g.id for g in groups.groups_of(db, a)}
                                                    & {g.id for g in groups.groups_of(db, b)})


def check_people(db: Session, owner_id: str, ids: list[str]) -> None:
    for uid in ids:
        u = db.get(User, uid)
        if uid == owner_id or u is None or u.is_agent or not _reachable_pair(db, owner_id, uid):
            raise BadRequest("you can only name people you are connected with or share a group with")


def create(db: Session, owner_id: str, *, sha256: str | None, payload: bytes | None, kind: str, title: str, note: str,
           meta: dict, release_policy: dict | None, commit_alg: str, salt: str | None) -> Seal:
    if len(json.dumps(meta)) > MAX_META:
        raise BadRequest("too much extra information for one seal")
    meta = {**meta, **({"title": title.strip()} if title.strip() else {}), **({"note": note.strip()} if note.strip() else {})}
    # Kinds of other modules ("collaboration_agreement", "ip_title_model") would pass a member's seal off as theirs.
    kind = kind if kind in MEMBER_KINDS else "generic"
    pol = service.normalize_policy(release_policy)
    named = [*(pol or {}).get("approvers", []), *(pol or {}).get("recipients", [])]
    check_people(db, owner_id, list(dict.fromkeys(named)))
    if pol and pol.get("not_before") and policy.parse_time(pol["not_before"]) <= utcnow():
        raise BadRequest("choose an opening date in the future")
    if payload is not None:
        if not payload or len(payload) > MAX_PAYLOAD:
            raise BadRequest(f"stored content must be 1 to {MAX_PAYLOAD // 1000} kB")
        stored = db.scalar(select(func.count()).select_from(Seal).where(
            Seal.owner_id == owner_id, Seal.origin == "member", Seal.ciphertext.is_not(None))) or 0
        if stored >= MAX_STORED:
            raise Conflict(f"you can keep at most {MAX_STORED} stored seals; erase one first")
        digest = hashlib.sha256(payload).hexdigest()
        # The server holds the content anyway; the public value is still blinded so it cannot be guessed from outside.
        commit_alg, salt = service.COMMIT_SALTED, secrets.token_hex(32)
        sha256 = service.salted_commitment(digest, salt)
    seal = service._create(db, owner_id, sha256 or "", kind, meta, pol, payload, commit_alg, "member", salt)
    for role, ids in (("approver", (pol or {}).get("approvers", [])), ("recipient", (pol or {}).get("recipients", []))):
        db.add_all(SealPerson(seal_id=seal.id, user_id=u, role=role) for u in ids)
    db.flush()
    for uid in (pol or {}).get("approvers", []):
        notify(db, uid, "seal.approval_requested", "You were named to approve opening a seal",
               "Open Seals to see who asked and what your approval does.", {"seal_id": seal.id})
    return seal


def get(db: Session, seal_id: str, user_id: str) -> Seal:
    """The seal, if this person may know it exists: owner; approver; recipient once it is released. Else NotFound."""
    seal = db.get(Seal, seal_id)
    if seal is None or not user_id:
        raise NotFound("seal not found")
    if seal.owner_id == user_id:
        return seal
    pol = seal.release_policy or {}
    if user_id in (pol.get("approvers") or []):
        return seal
    if user_id in (pol.get("recipients") or []) and service.is_released(seal):
        return seal
    raise NotFound("seal not found")


def value_known(db: Session, seal_id: str, user_id: str) -> Seal:
    """`get`, for the routes that say something about the sealed value: not for an approver while it is closed."""
    seal = get(db, seal_id, user_id)
    if seal.owner_id != user_id and not service.is_released(seal):
        raise Forbidden("not released yet")
    return seal


def _own(db: Session, seal_id: str, user_id: str) -> Seal:
    seal = db.get(Seal, seal_id)
    if seal is None or seal.owner_id != user_id:
        raise NotFound("seal not found")
    if seal.origin != "member":
        raise Conflict("this seal was made by another Agora feature; manage it there")
    return seal


def _people(db: Session, ids: list[str]) -> dict[str, User]:
    return {u.id: u for u in db.execute(select(User).where(User.id.in_(ids))).scalars()} if ids else {}


def view(db: Session, seal: Seal, viewer_id: str) -> dict[str, Any]:
    out = service.to_dict(db, seal)
    pol = seal.release_policy or {}
    owner = seal.owner_id == viewer_id
    people = _people(db, [seal.owner_id, *(pol.get("approvers") or []), *(pol.get("recipients") or [])])

    def person(uid: str) -> dict[str, Any]:
        u = people.get(uid)
        gone = uid.startswith(policy.GONE) or u is None or u.status != "active"
        return {"user_id": uid, "name": u.display_name if u and not gone else "Former member", "gone": gone}

    approved = {a["user_id"]: a["at"] for a in seal.approvals or []}
    out["title"] = (seal.meta or {}).get("title") or ""
    out["owner_name"] = person(seal.owner_id)["name"]
    out["is_owner"] = owner
    out["approvers"] = [{**person(u), "approved_at": approved.get(u)} for u in pol.get("approvers") or []]
    out["recipients"] = [person(u) for u in pol.get("recipients") or []] if owner else []
    out["my_approval"] = approved.get(viewer_id)
    out["can_approve"] = (viewer_id in (pol.get("approvers") or []) and seal.origin == "member" and not out["released"]
                          and viewer_id not in approved)
    out["can_open"] = seal.ciphertext is not None and (owner or (seal.origin == "member" and out["released"]))
    due = policy.due_at(pol)
    out["opens_after"] = policy.iso(due) if owner and due else None
    out["code_kept"] = owner and seal.salt_sealed is not None
    if not owner and not out["released"]:
        # Before it opens, an approver learns that it exists and when, not its value: the plain hash of a short text can
        # be guessed. The link of the chain gives the same away.
        out["sha256"] = None
        out["timestamp"] = {k: v for k, v in out["timestamp"].items() if k in ("at", "methods")}
    if not owner:  # the owner's notes, the other recipients and the check-in dates are the owner's business
        out["meta"] = {k: v for k, v in (seal.meta or {}).items() if k == "title"}
        if out["release_policy"]:
            out["release_policy"] = {k: v for k, v in pol.items() if k in ("type", "approvers", "k", "not_before")}
    return out


def mine(db: Session, user_id: str, limit: int, offset: int) -> list[dict[str, Any]]:
    rows = db.execute(select(Seal).where(Seal.owner_id == user_id).order_by(Seal.created_at.desc(), Seal.id)
                      .limit(limit).offset(offset)).scalars().all()
    return [view(db, s, user_id) for s in rows]


def shared_with(db: Session, user_id: str, limit: int, offset: int) -> list[dict[str, Any]]:
    """Seals that ask for my approval, and seals released to me. A sealed one naming me only as recipient is not shown."""
    from agora.modules.moderation import api as moderation

    ids = select(SealPerson.seal_id).where(SealPerson.user_id == user_id)
    rows = db.execute(select(Seal).where(Seal.id.in_(ids)).order_by(Seal.created_at.desc(), Seal.id)).scalars().all()
    blocked = moderation.blocked_ids(db, user_id)
    out = []
    for s in rows:
        approver = user_id in ((s.release_policy or {}).get("approvers") or [])
        if s.owner_id not in blocked and (approver or service.is_released(s)):
            out.append(s)
    return [view(db, s, user_id) for s in out[offset:offset + limit]]


def approve(db: Session, seal_id: str, user_id: str) -> Seal:
    seal = get(db, seal_id, user_id)
    if user_id not in ((seal.release_policy or {}).get("approvers") or []):
        raise Forbidden("not an approver for this seal")
    if seal.origin != "member":
        raise Conflict("this seal was made by another Agora feature; approve it there")
    was = seal.released_at
    service.approve(db, seal, user_id)
    if seal.released_at and not was:
        _announce(db, seal, skip=user_id)
    elif not was:
        notify(db, seal.owner_id, "seal.approved", "Someone approved opening your seal", "", {"seal_id": seal.id})
    return seal


def take_back(db: Session, seal_id: str, user_id: str) -> Seal:
    seal = service.lock(db, get(db, seal_id, user_id))
    if service.is_released(seal):
        raise Conflict("the seal is already open; an approval cannot be taken back")
    if seal.origin != "member":
        raise Conflict("this seal was made by another Agora feature; manage it there")
    seal.approvals = [a for a in seal.approvals or [] if a["user_id"] != user_id]
    db.flush()
    return seal


def _announce(db: Session, seal: Seal, skip: str = "") -> None:
    for uid in {seal.owner_id, *policy.audience(seal.release_policy)} - {skip}:
        if not uid.startswith(policy.GONE):
            notify(db, uid, "seal.released", "A seal has opened", "Its release rule was met.", {"seal_id": seal.id})


def replace_approver(db: Session, seal_id: str, owner_id: str, old: str, new: str) -> Seal:
    """Un-stick a rule whose approver can no longer act (account deleted, banned or deactivated). An approver who is
    still here can never be swapped out: that would let the owner decide alone."""
    seal = service.lock(db, _own(db, seal_id, owner_id))
    pol = dict(seal.release_policy or {})
    approvers = list(pol.get("approvers") or [])
    if service.is_released(seal):
        raise Conflict("the seal is already open")
    if old not in approvers:
        raise NotFound("approver not found")
    u = db.get(User, old)
    if not old.startswith(policy.GONE) and u is not None and u.status == "active":
        raise Conflict("this person can still approve; only someone who left Agora can be replaced")
    if new in approvers:
        raise BadRequest("this person is already an approver")
    check_people(db, owner_id, [new])
    pol["approvers"] = [new if a == old else a for a in approvers]
    seal.release_policy = pol
    seal.approvals = [a for a in seal.approvals or [] if a["user_id"] != old]
    db.execute(delete(SealPerson).where(SealPerson.seal_id == seal.id, SealPerson.user_id == old, SealPerson.role == "approver"))
    db.add(SealPerson(seal_id=seal.id, user_id=new, role="approver"))
    db.flush()
    notify(db, new, "seal.approval_requested", "You were named to approve opening a seal",
           "Open Seals to see who asked and what your approval does.", {"seal_id": seal.id})
    return seal


def check_in(db: Session, seal_id: str, owner_id: str) -> Seal:
    seal = service.lock(db, _own(db, seal_id, owner_id))
    if (seal.release_policy or {}).get("type") != "inactivity":
        raise Conflict("this seal has no check-in rule")
    if seal.released_at is not None:
        raise Conflict("the seal is already open")
    seal.release_policy = {**seal.release_policy, "last_check_in": policy.iso(utcnow()), "warned_at": None}  # type: ignore[dict-item]
    db.flush()
    return seal


def erase(db: Session, seal_id: str, owner_id: str) -> None:
    """Erase what the member can erase: stored content, keys, secret code, title, note, rule. The sealed value and its
    chain entry stay (the chain is append-only) without a link to the person."""
    seal = service.lock(db, _own(db, seal_id, owner_id))
    waiting = [] if seal.released_at else (seal.release_policy or {}).get("approvers") or []
    scrub(db, seal)
    for uid in waiting:
        if not uid.startswith(policy.GONE):
            notify(db, uid, "seal.withdrawn", "A seal you were asked to approve was erased by its owner", "", {})


def scrub(db: Session, seal: Seal) -> None:
    seal.ciphertext = seal.nonce = seal.wrapped_key = seal.key_nonce = None
    seal.salt_sealed = None
    seal.meta = {}
    seal.owner_id = "deleted"
    if seal.origin == "member":
        seal.release_policy, seal.approvals = None, []
        db.execute(delete(SealPerson).where(SealPerson.seal_id == seal.id))
    db.flush()


def forget_named(db: Session, user_id: str) -> None:
    """A named person deleted their account: they leave recipient lists; as an approver a placeholder keeps the rule as
    strict as it was (it is never loosened), and the owner is told they can name someone else."""
    named = select(SealPerson.seal_id).where(SealPerson.user_id == user_id)  # member seals; other features' are matched as text
    rows = db.execute(select(Seal).where(or_(Seal.id.in_(named), *(
        cast(col, Text).contains(user_id, autoescape=True) for col in (Seal.release_policy, Seal.approvals))))).scalars().all()
    for seal in rows:
        service.lock(db, seal)
        mark, pol = policy.GONE + new_id()[:8], dict(seal.release_policy or {})
        if "recipients" in pol:
            pol["recipients"] = [r for r in pol["recipients"] if r != user_id]
        was_approver = user_id in (pol.get("approvers") or [])
        pol = {k: [mark if a == user_id else a for a in v] if isinstance(v, list) else mark if v == user_id else v
               for k, v in pol.items()}
        seal.release_policy = pol
        seal.approvals = [{**a, "user_id": mark} if a["user_id"] == user_id else a for a in seal.approvals or []]
        approved = any(a["user_id"] == mark for a in seal.approvals)
        if was_approver and not approved and seal.owner_id != "deleted" and not service.is_released(seal):
            notify(db, seal.owner_id, "seal.approver_gone", "Someone named in your seal left Agora",
                   "Name another person so the seal can still open.", {"seal_id": seal.id})
    db.execute(delete(SealPerson).where(SealPerson.user_id == user_id))
    db.flush()


def run_due(db: Session) -> int:
    """Job: open date rules on time and run the check-in rules (warn first, then open). Returns how many opened."""
    now, opened = utcnow(), 0
    rows = db.execute(select(Seal).where(Seal.origin == "member", Seal.released_at.is_(None), Seal.owner_id != "deleted")
                      .order_by(Seal.created_at)).scalars().all()
    for seal in rows:
        pol = seal.release_policy
        if not pol:
            continue
        owner = db.get(User, seal.owner_id) if pol.get("type") == "inactivity" else None
        if pol.get("type") == "inactivity" and (owner is None or owner.status != "active"):
            # A banned or paused owner cannot check in: never open on that ground. The warning starts over later.
            if pol.get("warned_at"):
                seal.release_policy = {**pol, "warned_at": None}
            continue
        if policy.warn_due(pol, now):
            service.lock(db, seal)
            if policy.warn_due(seal.release_policy or {}, now):
                seal.release_policy = {**(seal.release_policy or {}), "warned_at": policy.iso(now)}
                opens = max(policy.due_at(pol) or now, now + timedelta(days=policy.WARN_GRACE_DAYS))
                notify(db, seal.owner_id, "seal.check_in_due", "Check in to keep your seal closed",
                       f"It opens for the people you chose after {opens:%d %B %Y} unless you check in.", {"seal_id": seal.id})
        elif service.mark_if_released(db, seal):
            _announce(db, seal)
            opened += 1
    db.flush()
    return opened
