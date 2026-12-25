"""Which opted-in labs are invited to a pilot, and who in them is told."""
from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.auth import Principal
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User
from agora.core.notify import notify

from .models import PMInvite, PMOptIn, PMPilot

log = logging.getLogger("agora.pilotmatch")
PEOPLE_FLOOR = 0.3  # members' work alone (no shared words) must be this close before their lab counts as a fit
LIVE = ("invited", "withheld", "accepted", "completed")
# A lab with an admin the maker blocked is not invited. The maker sees how many labs were, so that number must not change
# with their own blocks (it would say which lab, and who runs it): the invitation is recorded and never delivered.
UNSEEN = {"withheld": "invited", "lapsed": "expired"}
ANSWER_WITHIN = timedelta(days=14)


def shown_status(inv: PMInvite, now: datetime | None = None) -> str:
    """The status either side is told; an invitation past its two weeks has ended, whether or not the job has run."""
    status = UNSEEN.get(inv.status, inv.status)
    late = status == "invited" and inv.created_at is not None and aware(inv.created_at) <= (now or utcnow()) - ANSWER_WITHIN
    return "expired" if late else status


def mod():
    from agora.modules.moderation import api  # core module: an import error is an error, never "allowed"

    return api


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def lock_matching(db: Session) -> None:
    """Serialize "count this month's invites, then invite" until commit (Postgres; SQLite serializes writers)."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('pilotmatch.match'))"))


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", s.lower())}


def _month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def used_this_month(db: Session, group_ids: list[str], now: datetime, maker_id: str) -> dict[str, int]:
    """Invitations each lab had this month. This maker's withheld ones count for this maker only."""
    return dict(db.execute(select(PMInvite.group_id, func.count()).where(
        PMInvite.group_id.in_(group_ids), PMInvite.created_at >= _month_start(now),
        PMInvite.status.not_in(list(UNSEEN)) | PMInvite.pilot_id.in_(select(PMPilot.id).where(PMPilot.maker_id == maker_id))).group_by(PMInvite.group_id)).all())


def _people_boost(db: Session, p: PMPilot) -> dict[str, float]:
    """Per-group boost from people search on the pilot's field and method. The maker never sees it."""
    from agora.modules.matching import api as m

    try:
        hits = m.search_people(db, f"{p.field} {p.method} {p.title}", exclude_user_ids=[p.maker_id], limit=50)
    except Exception as exc:  # noqa: BLE001 - a ranking aid: without it labs are ranked by their description
        log.warning("people search failed for a pilot: %s", type(exc).__name__)
        return {}
    score = {h["user_id"]: float(h.get("score", 0)) for h in hits}
    out: dict[str, float] = {}
    for gid, uid in db.execute(select(GroupMember.group_id, GroupMember.user_id).where(
            GroupMember.user_id.in_(score), GroupMember.left_at.is_(None))):
        out[gid] = max(out.get(gid, 0.0), score[uid])
    return out


def admins_to_tell(db: Session, maker_id: str, admins: list[str]) -> list[str]:
    """Admins who may hear from this maker now: reachable, did not block or mute them, and Pilot Match is open to them
    (in a labs/alpha/beta release nobody outside the cohort is contacted). The maker's own block is `match`'s business."""
    m = mod()
    return [a for a in admins if release.may_use("pilotmatch", Principal(a)) and m.may_deliver(db, maker_id, a)
            and maker_id not in m.muted_ids(db, a)]


def human_admins(db: Session, group_ids: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for gid, uid in db.execute(select(GroupMember.group_id, GroupMember.user_id).join(User, User.id == GroupMember.user_id).where(
            GroupMember.group_id.in_(group_ids), GroupMember.left_at.is_(None), GroupMember.role == "admin",
            User.is_agent.is_(False))):
        out.setdefault(gid, []).append(uid)
    return out


def match(db: Session, pilot: PMPilot, now: datetime | None = None) -> list[PMInvite]:
    """Invite more opted-in groups until `target_labs` are invited or in (declined and expired ones are replaced)."""
    now = now or utcnow()
    if not mod().is_reachable(db, pilot.maker_id):
        return []
    boost = _people_boost(db, pilot)
    lock_matching(db)
    existing = dict(db.execute(select(PMInvite.group_id, PMInvite.status).where(PMInvite.pilot_id == pilot.id)).all())
    need = pilot.target_labs - sum(1 for s in existing.values() if s in LIVE)
    if need <= 0:
        return []
    caps = dict(db.execute(select(PMOptIn.group_id, PMOptIn.monthly_cap).where(
        PMOptIn.enabled.is_(True), PMOptIn.monthly_cap > 0)).all())
    makers = set(db.scalars(select(GroupMember.group_id).where(
        GroupMember.user_id == pilot.maker_id, GroupMember.left_at.is_(None))))
    ids = [g for g in caps if g not in existing and g not in makers]
    used, blocked = used_this_month(db, ids, now, pilot.maker_id), mod().blocked_by(db, pilot.maker_id)
    admins = human_admins(db, ids)
    want = _tokens(f"{pilot.field} {pilot.method} {pilot.title} {pilot.tool_description}")
    cands: list[tuple[float, Group]] = []
    for g in db.scalars(select(Group).where(Group.id.in_(ids), Group.status == "open")):
        if used.get(g.id, 0) >= caps[g.id] or blocked & set(admins.get(g.id, [])):
            continue
        overlap = len(want & _tokens(f"{g.name} {g.description}")) / max(1, len(want))
        people = boost.get(g.id, 0.0)
        if overlap > 0 or people >= PEOPLE_FLOOR:
            cands.append((overlap + people, g))
    cands.sort(key=lambda x: (-x[0], x[1].id))
    made: list[PMInvite] = []
    for score, g in cands:
        if len(made) >= need:
            break
        tell = admins_to_tell(db, pilot.maker_id, admins.get(g.id, []))
        if not tell:
            continue
        withheld = any(pilot.maker_id in mod().blocked_by(db, a) for a in admins.get(g.id, []))
        inv = PMInvite(pilot_id=pilot.id, group_id=g.id, score=round(score, 4), created_at=now,
                       status="withheld" if withheld else "invited")
        db.add(inv)
        db.flush()
        made.append(inv)
        for uid in [] if withheld else tell:
            notify(db, uid, "pilotmatch.invite", "A tool maker invites your lab to a pilot", "Open it to read the terms.",
                   {"invite_id": inv.id, "actor_id": pilot.maker_id})
    return made
