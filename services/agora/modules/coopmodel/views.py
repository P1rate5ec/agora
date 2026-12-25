"""What members read. Names are looked up once per page, never per row."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.ids import utcnow
from agora.core.models import Group

from . import access, exits, rounds, votes
from .models import (
    CMContribution,
    CMCoop,
    CMInvite,
    CMLicense,
    CMMember,
    CMModelVersion,
    CMPurge,
    CMRound,
    CMStatement,
)
from .rules import STATEMENT


def _summary(coop: CMCoop) -> dict[str, Any]:
    return {"id": coop.id, "name": coop.name, "purpose": coop.purpose, "base_model": coop.base_model,
            "rulebook": coop.rulebook, "rulebook_version": coop.rulebook_version, "status": coop.status,
            "training_location": coop.training_location, "statement": STATEMENT}


def coop_view(db: Session, coop: CMCoop, user_id: str) -> dict[str, Any]:
    ms = [m for m in access.members(db, coop.id, None) if m.status in ("active", "left")]
    names = access.group_names(db, {m.group_id for m in ms})
    reps = access.user_names(db, {m.rep_user_id for m in ms if m.status == "active"})
    units = votes.active_units(db, coop.id)
    mine = access.seats(db, coop, user_id)
    return {**_summary(coop), "council_group_id": coop.council_group_id,
            "members": [{"group_id": m.group_id, "group_name": names.get(m.group_id, "A former group"), "status": m.status,
                         "representative": reps.get(m.rep_user_id) if m.status == "active" else None,
                         "units": units.get(m.group_id, 0),
                         "leaving_at": exits.aware(m.leaving_at).isoformat() if m.leaving_at else None} for m in ms],
            "my_groups": [{"group_id": s.member.group_id, "group_name": names.get(s.member.group_id, ""),
                           "is_representative": s.is_rep, "is_admin": s.is_admin, "seat_empty": not s.member.rep_user_id}
                          for s in mine],
            "todo": _todo(db, coop, mine, user_id) if coop.status == "active" else _purge_todo(db, coop, mine)}


def _todo(db: Session, coop: CMCoop, mine: list[access.Seat], user_id: str) -> list[dict[str, Any]]:
    """What waits for this person, in the order it should be done."""
    out: list[dict[str, Any]] = [{"kind": "representative", "id": s.member.group_id} for s in mine
                                 if s.is_admin and not s.member.rep_user_id]
    rep = next((s.member for s in mine if s.is_rep), None)
    if rep is None:
        return out
    out += [{"kind": "vote", "id": d["id"]} for d in votes.views(db, votes.open_decisions(db, coop.id), user_id) if d["can_vote"]]
    out += [{"kind": "check_data", "id": i} for i in db.execute(select(CMContribution.id).where(
        CMContribution.coop_id == coop.id, CMContribution.status == "pending", CMContribution.group_id != rep.group_id)).scalars()]
    r = rounds.open_round(db, coop.id)
    if r is not None and r.status == "reported" and rep.group_id in rounds.checkers(db, coop, r, r.reported_group_id or ""):
        out.append({"kind": "check_model", "id": r.id})
    if r is not None and r.status == "planned" and rep.group_id in r.weights:
        out.append({"kind": "record_result", "id": r.id})
    out += [{"kind": "decide_application", "id": m.id} for m in access.members(db, coop.id, "pending")
            if not any(d.subject_id == m.id for d in votes.open_decisions(db, coop.id))]
    return out + _purge_todo(db, coop, mine)


def _purge_todo(db: Session, coop: CMCoop, mine: list[access.Seat]) -> list[dict[str, Any]]:
    gids = {s.member.group_id for s in mine if s.is_rep}
    return [{"kind": "delete_copies", "id": p.id} for p in db.execute(select(CMPurge).where(
        CMPurge.coop_id == coop.id)).scalars() if gids & set(p.waiting)]


def mine(db: Session, user_id: str, limit: int, offset: int) -> list[dict[str, Any]]:
    """Co-ops of every group the person is in. Plain members get the summary; `can_open` says who may see more."""
    in_groups = {g.id: g for g in groups.groups_of(db, user_id)}
    if not in_groups:
        return []
    rows = db.execute(select(CMCoop, CMMember).join(CMMember, CMMember.coop_id == CMCoop.id).where(
        CMMember.group_id.in_(in_groups), CMMember.status == "active").order_by(CMCoop.created_at.desc(), CMCoop.id)).all()
    seen: dict[str, dict[str, Any]] = {}
    for coop, m in rows:
        gm = groups.membership(db, m.group_id, user_id)
        may = m.rep_user_id == user_id or (gm is not None and gm.role == "admin")
        v = seen.setdefault(coop.id, {**_summary(coop), "members": [], "can_open": False})
        v["can_open"] = v["can_open"] or may
    page = dict(list(seen.items())[offset:offset + limit])
    for m in db.execute(select(CMMember).where(CMMember.coop_id.in_(page), CMMember.status == "active")).scalars():
        page[m.coop_id]["members"].append({"group_id": m.group_id, "status": m.status})
    return list(page.values())


def _outsider(db: Session, coop: CMCoop) -> dict[str, Any]:
    """For someone deciding whether to apply: the agreement in full, and who is in it by name only for groups that are
    listed publicly anyway."""
    from agora.modules.groups import api as gapi

    ids = [m.group_id for m in access.members(db, coop.id)]
    rows = db.execute(select(Group).where(Group.id.in_(ids))).scalars().all() if ids else []
    return {**_summary(coop), "member_count": len(ids),
            "public_members": sorted(g.name for g in rows if gapi.is_listed(g, set()))}


def my_invites(db: Session, user_id: str) -> list[dict[str, Any]]:
    from agora.modules.moderation import api as moderation

    rows = db.execute(select(CMInvite, CMCoop).join(CMCoop, CMCoop.id == CMInvite.coop_id).where(
        CMInvite.user_id == user_id, CMInvite.status == "pending", CMInvite.expires_at > utcnow(),
        CMCoop.status == "active").order_by(CMInvite.created_at.desc()).limit(50)).all()
    names = access.user_names(db, {i.invited_by for i, _ in rows})
    blocked = moderation.blocked_ids(db, user_id)
    return [{"id": i.id, "expires_at": exits.aware(i.expires_at).isoformat(), "invited_by": names.get(i.invited_by, ""),
             "coop": _outsider(db, c)} for i, c in rows if i.invited_by not in blocked]


def coop_invites(db: Session, coop: CMCoop) -> list[dict[str, Any]]:
    rows = list(db.execute(select(CMInvite).where(CMInvite.coop_id == coop.id, CMInvite.status == "pending",
                                                  CMInvite.expires_at > utcnow()).limit(200)).scalars())
    names = access.user_names(db, {i.user_id for i in rows})
    return [{"id": i.id, "user_id": i.user_id, "name": names.get(i.user_id, ""),
             "expires_at": exits.aware(i.expires_at).isoformat()} for i in rows]


def my_applications(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Applications of groups the person runs, answered ones included, so a "no" is not silent."""
    ids = [g.id for g in groups.groups_of(db, user_id)]
    ids = [i for i in ids if (gm := groups.membership(db, i, user_id)) is not None and gm.role == "admin"]
    if not ids:
        return []
    rows = db.execute(select(CMMember, CMCoop).join(CMCoop, CMCoop.id == CMMember.coop_id).where(
        CMMember.group_id.in_(ids), CMMember.status.in_(("pending", "declined"))).order_by(
        CMMember.updated_at.desc()).limit(50)).all()
    names = access.group_names(db, {m.group_id for m, _ in rows})
    return [{"member_id": m.id, "group_id": m.group_id, "group_name": names.get(m.group_id, ""), "status": m.status,
             "coop_id": c.id, "coop_name": c.name} for m, c in rows]


def applications(db: Session, coop: CMCoop) -> list[dict[str, Any]]:
    ms = access.members(db, coop.id, "pending")
    names, people = access.group_names(db, {m.group_id for m in ms}), access.user_names(db, {m.rep_user_id for m in ms})
    voted = {d.subject_id for d in votes.open_decisions(db, coop.id)}
    return [{"member_id": m.id, "group_id": m.group_id, "group_name": names.get(m.group_id, ""),
             "representative": people.get(m.rep_user_id, ""), "vote_open": m.id in voted} for m in ms]


def contribution_view(c: CMContribution) -> dict[str, Any]:
    return {"id": c.id, "group_id": c.group_id, "name": c.name, "descriptor": c.descriptor, "sha256": c.sha256,
            "seal_id": c.seal_id, "weight": c.weight, "status": c.status, "checked_by_group": c.checked_by_group,
            "note": c.note, "created_at": c.created_at.isoformat()}


def version_view(v: CMModelVersion) -> dict[str, Any]:
    return {"id": v.id, "version": v.version, "sha256": v.sha256, "status": v.status, "shares_bps": v.shares,
            "shares_total_bps": sum(v.shares.values()), "register_history": v.register_history, "round_id": v.round_id,
            "ip_record_id": v.ip_record_id, "licence": v.licence, "terms": v.terms or {}, "evidence": v.evidence or {},
            "created_at": v.created_at.isoformat()}


def license_view(x: CMLicense) -> dict[str, Any]:
    return {"id": x.id, "version_id": x.version_id, "licensee": x.licensee, "terms": x.terms, "ended": x.ended,
            "created_at": x.created_at.isoformat()}


def statement_view(s: CMStatement) -> dict[str, Any]:
    return {"id": s.id, "version_id": s.version_id, "period": s.period, "amount_minor": s.amount_minor, "currency": s.currency,
            "reserve_minor": s.reserve_minor, "lines": s.lines, "statement_only": True, "created_at": s.created_at.isoformat(),
            "note": "A computation only. Any payout goes through payments/escrow in sandbox."}


def purge_view(p: CMPurge, names: dict[str, str]) -> dict[str, Any]:
    return {"id": p.id, "group_id": p.group_id, "group_name": names.get(p.group_id, "A former group"), "items": p.items,
            "waiting": p.waiting, "confirmed": p.confirmed, "created_at": p.created_at.isoformat()}


def former_shares(db: Session, user_id: str) -> list[dict[str, Any]]:
    """For admins of a group that left: the versions it still co-owns, its own line of every split, and whether the
    others deleted its data. Nothing about the other groups."""
    ids = [g.id for g in groups.groups_of(db, user_id) if (gm := groups.membership(db, g.id, user_id)) and gm.role == "admin"]
    if not ids:
        return []
    out = []
    rows = db.execute(select(CMMember, CMCoop).join(CMCoop, CMCoop.id == CMMember.coop_id).where(
        CMMember.group_id.in_(ids), CMMember.status == "left").order_by(CMMember.left_at.desc()).limit(50)).all()
    names = access.group_names(db, {m.group_id for m, _ in rows})
    coop_ids = {c.id for _, c in rows}
    versions = db.execute(select(CMModelVersion).where(CMModelVersion.coop_id.in_(coop_ids))
                          .order_by(CMModelVersion.version)).scalars().all() if rows else []
    statements = db.execute(select(CMStatement).where(CMStatement.coop_id.in_(coop_ids))).scalars().all() if rows else []
    purges = db.execute(select(CMPurge).where(CMPurge.coop_id.in_(coop_ids))).scalars().all() if rows else []
    for m, c in rows:
        gid = m.group_id
        out.append({
            "coop_id": c.id, "coop_name": c.name, "group_id": gid, "group_name": names.get(gid, ""),
            "left_at": exits.aware(m.left_at).isoformat() if m.left_at else None,
            "versions": [{"id": v.id, "version": v.version, "sha256": v.sha256, "status": v.status,
                          "share_bps": v.shares[gid]} for v in versions if v.coop_id == c.id and gid in v.shares],
            "income": [{"period": s.period, "currency": s.currency, "amount_minor": ln["amount_minor"]}
                       for s in statements if s.coop_id == c.id for ln in s.lines if ln["group_id"] == gid],
            "copies": [{"answered": len(p.confirmed), "waiting": len(p.waiting)} for p in purges
                       if p.coop_id == c.id and p.group_id == gid]})
    return out


def page(db: Session, model: Any, coop_id: str, limit: int, offset: int, newest: bool = False) -> list[Any]:
    order = (model.created_at.desc(), model.id.desc()) if newest else (model.created_at, model.id)
    return list(db.execute(select(model).where(model.coop_id == coop_id).order_by(*order).limit(limit).offset(offset)).scalars())


def round_page(db: Session, coop_id: str, limit: int, offset: int) -> list[dict[str, Any]]:
    return rounds.round_views(list(db.execute(select(CMRound).where(CMRound.coop_id == coop_id).order_by(CMRound.number)
                                              .limit(limit).offset(offset)).scalars()))
