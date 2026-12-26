"""Research requests: post, edit, close, extend, staff review, the browse list and matching amateurs."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events, groups, release
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group

from . import common, profiles, rules
from .location import region_problem
from .models import PAClaim, PAProfile, PARequest, PASubmission


def _prepare(db: Session, requester_id: str, data: dict) -> dict:
    data = dict(data)
    if data["kind"] not in rules.REQUEST_KINDS:
        raise BadRequest(f"kind must be one of {rules.REQUEST_KINDS}")
    credit = data["credit_type"]
    if credit not in rules.CREDIT_TYPES:
        raise BadRequest(f"credit_type must be one of {rules.CREDIT_TYPES}")
    if (needs := rules.CREDIT_NEEDS.get(credit)) and not release.is_running(needs):  # never promise what cannot be given
        raise BadRequest("that kind of credit is not available on Agora yet: choose another one")
    if credit == "paid":
        common.require_adult(db, requester_id)
        if not data.get("pay_amount_minor"):
            raise BadRequest("a paid request needs pay_amount_minor")
        if data["pay_amount_minor"] > rules.MAX_PAY_MINOR:
            raise BadRequest("that amount is above what a test payment allows")
        data["currency"] = data.get("currency", "USD").upper()
        if data["currency"] not in rules.CURRENCIES:
            raise BadRequest(f"currency must be one of {rules.CURRENCIES}")
    else:
        data["pay_amount_minor"] = None
    if credit == "co_authorship" and not data.get("credit_group_id"):
        raise BadRequest("co_authorship credit needs credit_group_id (your group, where the ledger entry is logged)")
    if credit != "co_authorship":
        data["credit_group_id"] = None
    if data.get("credit_group_id"):
        groups.require_member(db, data["credit_group_id"], requester_id)
    if bad := [e for e in data.get("required_equipment", []) if e not in rules.EQUIPMENT_KINDS]:
        raise BadRequest(f"unknown equipment kind: {bad[0]}")
    if p := region_problem(data.get("region", "")):
        raise BadRequest(p)
    data["data_format"] = rules.data_format(data.get("data_format"))
    data["deadline"] = _future(data.get("deadline"))
    return data


def _future(deadline: datetime | None) -> datetime | None:
    if common.past(deadline):
        raise BadRequest("the deadline is in the past")
    return common.aware(deadline)


def _reasons(r: PARequest) -> list[str]:
    fields = (r.data_format or {}).get("fields", {})
    words = [r.title, r.specs, r.safety_notes, r.region, *r.required_skills]
    for name, spec in fields.items():
        words += [name.replace("_", " "), spec.get("unit", ""), *spec.get("values", [])]
    return rules.safety_reasons(" \n".join(words), r.declared_hazards, r.declared_human_subjects,
                                r.declared_protected_species)


def create_request(db: Session, requester_id: str, data: dict) -> PARequest:
    data = _prepare(db, requester_id, data)
    common.limit(db, requester_id, "request", 20)
    r = PARequest(requester_id=requester_id, **data)
    r.review_reasons = _reasons(r)
    r.status = "pending_review" if r.review_reasons else "open"
    db.add(r)
    db.flush()
    if r.status == "pending_review":
        _report(db, r)
    events.publish(db, "proam.request_created", {"request_id": r.id, "status": r.status})
    return r


def _own(db: Session, rid: str, user_id: str) -> PARequest:
    r = common.lock_request(db, rid)
    if r.requester_id != user_id:
        raise NotFound("request not found")
    return r


def edit_request(db: Session, rid: str, user_id: str, data: dict) -> PARequest:
    """Only while nobody has offered or been chosen: what a taker agreed to never changes under them."""
    r = _own(db, rid, user_id)
    if r.status == "closed":
        raise Conflict("this request is closed")
    if db.execute(select(PAClaim.id).where(PAClaim.request_id == r.id, PAClaim.status.in_(common.LIVE_CLAIMS))).first():
        raise Conflict("someone has offered to do this; you can only move the deadline or close the request")
    before = r.status
    for k, v in _prepare(db, user_id, data).items():
        setattr(r, k, v)
    r.review_reasons = _reasons(r)
    # A request that staff stopped or have not looked at yet goes back to them, whatever the new words say.
    held = bool(r.review_reasons) or before in ("blocked", "pending_review")
    r.status = "pending_review" if held else "open"
    db.flush()
    if held and before != "pending_review":
        _report(db, r)
    return r


def set_deadline(db: Session, rid: str, user_id: str, deadline: datetime) -> PARequest:
    r = _own(db, rid, user_id)
    if r.status not in ("open", "expired", "pending_review"):
        raise Conflict("this request can no longer be changed")
    r.deadline = _future(deadline)
    if r.status == "expired":
        r.status = "open"
    db.flush()
    return r


def end_claims(db: Session, r: PARequest, pending: str, assigned: str, why: str) -> None:
    """Close the offers on a request that stops. Work already sent in stays to be checked."""
    claims = db.execute(select(PAClaim).where(PAClaim.request_id == r.id,
                                              PAClaim.status.in_(("pending", "assigned")))).scalars().all()
    last = common.latest_submissions(db, [c.id for c in claims])
    for c in claims:
        if c.status == "assigned" and (s := last.get(c.id)) and s.status == "submitted":
            continue
        c.status = pending if c.status == "pending" else assigned
        common.tell(db, c.user_id, "proam.ended", r, why, claim_id=c.id)


def close_request(db: Session, rid: str, user_id: str) -> PARequest:
    r = _own(db, rid, user_id)
    if r.status == "closed":
        raise Conflict("already closed")
    r.status = "closed"
    end_claims(db, r, "declined", "cancelled", "A request you offered to help with was closed")
    db.flush()
    return r


def _report(db: Session, r: PARequest) -> None:
    from agora.modules.moderation import api as mod

    # Filed by Agora itself (the requester is the subject, not the reporter) with a fixed reason code; the rule hits
    # go in the details.
    mod.system_report(db, "other", f"proam_request:{r.id}", "other",
                      ("proam: " + ", ".join(r.review_reasons) + " | " + r.title)[:2000], target_user_id=r.requester_id)


def review(db: Session, rid: str, moderator_id: str, approve: bool, note: str) -> PARequest:
    """Approve a held request, or turn it down. Turning down also works on an open one (take it down)."""
    r = common.lock_request(db, rid)
    if r.requester_id == moderator_id:
        raise Forbidden("someone else has to review your own request")
    if r.status != "pending_review" and not (r.status == "open" and not approve):
        raise Conflict("not awaiting review")
    r.status = ("expired" if common.past(r.deadline) else "open") if approve else "blocked"
    r.review_note, r.reviewed_by = note[:500], moderator_id
    if not approve:
        end_claims(db, r, "declined", "cancelled", "A request you offered to help with was stopped by Agora staff")
    db.flush()
    common.tell(db, r.requester_id, "proam.review", r,
                "Your request was " + ("approved" if approve else "not approved"), common.about(r, note))
    return r


def get_request(db: Session, rid: str) -> PARequest:
    r = db.get(PARequest, rid)
    if r is None:
        raise NotFound("request not found")
    return r


def own_request(db: Session, rid: str, user_id: str) -> PARequest:
    r = get_request(db, rid)
    if r.requester_id != user_id:
        raise NotFound("request not found")
    return r


def visible_request(db: Session, rid: str, user_id: str) -> PARequest:
    """The requester; anyone while it is open; someone with an offer on it, unless its text is held or stopped."""
    r = get_request(db, rid)
    if r.requester_id == user_id:
        return r
    mine = db.execute(select(PAClaim.status).where(PAClaim.request_id == rid, PAClaim.user_id == user_id)).scalars().all()
    seen = (r.status == "open" or bool({"assigned", "accepted"} & set(mine))
            or (bool(mine) and r.status in ("closed", "expired")))
    if not seen or not common.may_reach(db, user_id, r.requester_id):
        raise NotFound("request not found")
    if r.credit_type == "paid" and not mine:
        common.require_adult(db, user_id)
    return r


def _counts(db: Session, rids: list[str]) -> tuple[dict, dict, dict]:
    """Per request: live takers, offers waiting for an answer, submissions waiting to be checked."""
    taken: dict[str, int] = {}
    offers: dict[str, int] = {}
    if rids:
        for rid, status, n in db.execute(select(PAClaim.request_id, PAClaim.status, func.count())
                                         .where(PAClaim.request_id.in_(rids), PAClaim.status.in_(common.LIVE_CLAIMS))
                                         .group_by(PAClaim.request_id, PAClaim.status)):
            taken[rid] = taken.get(rid, 0) + n
            if status == "pending":
                offers[rid] = n
    to_check = {} if not rids else dict(db.execute(
        select(PASubmission.request_id, func.count()).where(PASubmission.request_id.in_(rids),
                                                            PASubmission.status == "submitted")
        .group_by(PASubmission.request_id)).all())
    return taken, offers, to_check


def views(db: Session, rows: list[PARequest], viewer_id: str, owner: bool = False) -> list[dict]:
    taken, offers, to_check = _counts(db, [r.id for r in rows])
    who = common.names(db, [r.requester_id for r in rows])
    gids = {r.credit_group_id for r in rows if owner and r.credit_group_id}
    group_names = dict(db.execute(select(Group.id, Group.name).where(Group.id.in_(gids))).all()) if gids else {}
    out = []
    for r in rows:
        mine = owner or r.requester_id == viewer_id
        d: dict[str, Any] = {
            "id": r.id, "title": r.title, "kind": r.kind, "specs": r.specs, "data_format": r.data_format,
            "status": "expired" if r.status == "open" and common.past(r.deadline) else r.status,
            "deadline": common.aware(r.deadline).isoformat() if r.deadline else None,  # type: ignore[union-attr]
            "region": r.region, "required_equipment": r.required_equipment, "required_skills": r.required_skills,
            "credit_type": r.credit_type, "safety_notes": r.safety_notes, "requester_id": r.requester_id,
            "requester_name": who.get(r.requester_id, "Former member"), "pay_amount_minor": r.pay_amount_minor,
            "currency": r.currency, "max_takers": r.max_takers,
            "spots_left": max(0, r.max_takers - taken.get(r.id, 0))}
        if mine:
            d.update(review_reasons=r.review_reasons, review_note=r.review_note, credit_group_id=r.credit_group_id,
                     credit_group_name=group_names.get(r.credit_group_id or ""), offers_waiting=offers.get(r.id, 0),
                     to_check=to_check.get(r.id, 0), declared_hazards=r.declared_hazards,
                     declared_human_subjects=r.declared_human_subjects,
                     declared_protected_species=r.declared_protected_species)
        out.append(d)
    return out


def view(db: Session, r: PARequest, viewer_id: str, owner: bool = False) -> dict:
    return views(db, [r], viewer_id, owner)[0]


def score(prof: PAProfile, r: PARequest) -> float:
    """How well a profile fits one request. Tier plays no part: this is fit, not a ranking of people."""
    kinds = {e.get("kind") for e in prof.equipment}
    need = set(r.required_equipment)
    if need and not (need & kinds):
        return 0.0
    s = 3.0 * (len(need & kinds) / len(need) if need else 0.5)
    skills = {x.lower() for x in prof.skills}
    rs = {x.lower() for x in r.required_skills}
    s += 2.0 * (len(rs & skills) / len(rs)) if rs else 0.5
    if r.region and prof.region:
        a, b = r.region.upper(), prof.region.upper()
        s += 1.5 if a == b else 0.75 if a.split("-")[0] == b.split("-")[0] else 0.0
    return round(s, 3)


def in_region(wanted: str, region: str) -> bool:
    """'CA' covers 'CA-ON'. A request with no region is open to everyone."""
    a, b = wanted.strip().casefold(), region.strip().casefold()
    return not a or not b or a == b or b.startswith(a + "-") or a.startswith(b + "-")


def open_for(db: Session, user_id: str, *, region: str = "", equipment: str = "", kind: str = "", q: str = "",
             limit: int = 100, offset: int = 0) -> list[dict]:
    prof = profiles.profile_of(db, user_id)
    stmt = select(PARequest).where(PARequest.status == "open", PARequest.requester_id != user_id)
    if kind:
        stmt = stmt.where(PARequest.kind == kind)
    if not common.is_adult(db, user_id):
        stmt = stmt.where(PARequest.credit_type != "paid")
    rows = db.execute(stmt.order_by(PARequest.created_at.desc(), PARequest.id).limit(2000)).scalars().all()
    now, needle = utcnow(), q.strip().casefold()
    rows = [r for r in rows if not common.past(r.deadline, now) and in_region(region, r.region)
            and (not equipment or not r.required_equipment or equipment in r.required_equipment)
            and (not needle or needle in f"{r.title} {r.specs}".casefold())]
    ok = common.reachable_from(db, user_id, [r.requester_id for r in rows])
    fits = {r.id: score(prof, r) if prof else None for r in rows}
    rows = sorted((r for r in rows if r.requester_id in ok), key=lambda r: -(fits[r.id] or 0))[offset:offset + limit]
    return [{**d, "match_score": fits[d["id"]]} for d in views(db, rows, user_id)]


def mine(db: Session, user_id: str, limit: int = 100, offset: int = 0) -> list[dict]:
    rows = db.execute(select(PARequest).where(PARequest.requester_id == user_id)
                      .order_by(PARequest.created_at.desc(), PARequest.id).limit(limit).offset(offset)).scalars().all()
    return views(db, list(rows), user_id, owner=True)


def matches(db: Session, r: PARequest, limit: int = 20) -> list[dict]:
    """Amateurs whose profile fits. Nothing until the request is open (a held request reaches nobody)."""
    if r.status != "open":
        return []
    profs = db.execute(select(PAProfile).where(PAProfile.visible.is_(True), PAProfile.user_id != r.requester_id)).scalars().all()
    fit = [(score(p, r), p) for p in profs]
    fit = [(sc, p) for sc, p in fit if sc > 0]
    ok = common.reachable_from(db, r.requester_id, [p.user_id for _, p in fit])
    if r.credit_type == "paid":
        from agora.modules.moderation import api as mod

        ok -= set(mod.minor_ids(db, ok))
    best = sorted((x for x in fit if x[1].user_id in ok), key=lambda x: (-x[0], x[1].user_id))[:limit]
    who = common.names(db, [p.user_id for _, p in best])
    return [{"user_id": p.user_id, "display_name": who.get(p.user_id, ""), "score": sc, "tier": p.tier,
             "equipment": [e.get("kind") for e in p.equipment], "region": p.region} for sc, p in best]
