"""Rank flair for many members at once (forum lists), in a fixed number of queries.

Same answer as `awards.flair_for` (one `public_view` per member): None for agents, unknown, inactive or blocked
members, a younger/adult pair the rule keeps apart, a rank the owner does not show this viewer, or one under review;
else {tier, level, step, name, label}. Only a younger member in the list falls back to the per-member pair rule."""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.models import User

from . import karma
from . import rules as R
from . import service as svc
from .models import ReputationCredit, ReputationGroupSettings, ReputationItem, ReputationSettings

log = logging.getLogger("agora.reputation")


def _vote_radiants(db: Session, ids: set[str]) -> dict[str, int]:
    """karma.breakdown(...) summed, for many authors (no `since`)."""
    c = karma.cfg()
    q = select(ReputationItem).where(ReputationItem.author_id.in_(ids), ReputationItem.removed.is_(False))
    if not c.get("anonymous_items_earn", False):
        q = q.where(ReputationItem.anonymous.is_(False))
    items = list(db.scalars(q))
    gids = {i.group_id for i in items if i.group_id}
    off = {g.group_id for g in db.scalars(select(ReputationGroupSettings).where(
        ReputationGroupSettings.group_id.in_(gids)))
        if not g.recognition_enabled} if gids else set()
    per: dict[str, dict[str, int]] = defaultdict(lambda: {k: 0 for k in karma.KINDS})
    for i in items:
        if i.group_id in off:
            continue
        per[i.author_id][i.kind] += karma.item_radiants(i.net)
    floor = int(c.get("kind_floor", -100))
    return {uid: sum(max(v, floor) for v in kinds.values()) for uid, kinds in per.items()}


def _gate(step: int, row: ReputationSettings | None) -> int:
    first_bombadil = 4 * len(R.LEVELS) + 1
    if step >= first_bombadil and R.rules().get("bombadil_requires_nod") and not (row and row.bombadil_nod):
        return first_bombadil - 1
    return step


def flair_many(db: Session, user_ids: list[str], viewer_id: str | None) -> dict[str, dict[str, Any] | None]:
    from .awards import _teen_pair_ok

    ids = list(dict.fromkeys(u for u in user_ids if u))
    out: dict[str, dict[str, Any] | None] = dict.fromkeys(ids)
    if not ids:
        return out
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids))) if svc.is_human_member(u)}
    try:
        from agora.modules.moderation import api as mod

        blocked = set(mod.blocked_ids(db, viewer_id)) if viewer_id else set()
        minors = set(mod.minor_ids(db, set(users) | ({viewer_id} if viewer_id else set())))
    except Exception:  # noqa: BLE001 - moderation missing: fail closed (review L7), no rank shown
        return out
    settings = {r.user_id: r for r in db.scalars(select(ReputationSettings).where(ReputationSettings.user_id.in_(users)))}
    shown: set[str] = set()
    need_conn: set[str] = set()
    for uid in users:
        if (r := settings.get(uid)) is not None and r.under_review:
            continue  # rank withheld while under review
        if uid == viewer_id:
            shown.add(uid)
            continue
        if uid in blocked:
            continue
        if not viewer_id:
            if uid in minors:
                continue
        elif (uid in minors) != (viewer_id in minors) and not _teen_pair_ok(db, uid, viewer_id):
            continue  # the pair rule, per member only for a younger/adult pair
        row = settings.get(uid)
        level = row.rank_visibility if row else (R.MINOR_DEFAULT_VISIBILITY if uid in minors else R.DEFAULT_VISIBILITY)
        if level == "public":
            shown.add(uid)
        elif level == "connections" and viewer_id:
            need_conn.add(uid)
    if need_conn:
        try:
            from agora.modules.requests import api as req

            shown |= set(req.connections_of(db, viewer_id or "")) & need_conn
        except Exception:  # noqa: BLE001 - requests missing: nobody counts as connected
            log.debug("requests module unavailable")
    if not shown:
        return out
    ledger = dict(db.execute(select(ReputationCredit.user_id, func.coalesce(func.sum(ReputationCredit.amount), 0))
                             .where(ReputationCredit.user_id.in_(shown)).group_by(ReputationCredit.user_id)).all())
    votes = _vote_radiants(db, shown)
    for uid in shown:
        total = int(ledger.get(uid, 0) or 0) + votes.get(uid, 0)
        row = settings.get(uid)
        step = max(_gate(R.step_for(total), row), _gate(row.highest_step, row) if row else 1)
        tier, level = R.name_of(step)
        name = f"{tier} · {level}"
        out[uid] = {"tier": tier, "level": level, "step": step, "name": name, "label": name}
    return out
