"""Staff view of dead side-effect rows (Kimi H1 ops gap). Counts and ids only: never payload contents.

Money kinds (kinds of a `money` module in the release manifest, and every isolated kind) are quarantined: an
ambiguous money state is reconciled by hand with `agora.ops.money_inventory`, never replayed from here.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import release, sideeffects
from agora.core.auth import Principal
from agora.core.errors import Conflict, NotFound
from agora.core.sideeffects import SideEffect

from . import service


def _money_prefixes() -> set[str]:
    mods = json.loads(release.DEFAULT_MANIFEST.read_text()).get("modules", {})
    return {n for n, e in mods.items() if e.get("money")}


def is_money_kind(kind: str) -> bool:
    return kind.split(".", 1)[0] in _money_prefixes() or kind in sideeffects._isolated


def dead_counts(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(SideEffect.kind, func.count(), func.min(SideEffect.created_at))
                      .where(SideEffect.status == "dead").group_by(SideEffect.kind).order_by(SideEffect.kind)).all()
    return [{"kind": k, "dead": int(n), "oldest_at": service_iso(oldest), "replayable": not is_money_kind(k)}
            for k, n, oldest in rows]


def service_iso(dt: Any) -> str | None:
    return None if dt is None else sideeffects._aware(dt).isoformat()


def replay(db: Session, p: Principal, row_id: str) -> dict[str, Any]:
    row = db.get(SideEffect, row_id)
    if row is None or row.status != "dead":
        raise NotFound("no dead-lettered item with that id")
    if is_money_kind(row.kind):
        raise Conflict("Money side effects are quarantined: a dead money item has an ambiguous provider state and must "
                       "be reconciled by hand (agora.ops.money_inventory), not replayed here.")
    service.record(db, p, "staffaudit.outbox_replay", (), ("side_effect", row.id), row.kind)
    sideeffects.replay_dead(db, [row.id])
    return {"id": row.id, "kind": row.kind, "status": "pending"}
