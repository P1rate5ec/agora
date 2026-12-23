"""Staff view of dead side-effect rows (Kimi H1 ops gap). Counts and ids only: never payload contents.

Review L9: replay is an ALLOWLIST of kinds whose handlers only bring an engine to a state (add or remove members,
block, deactivate, mirror, hide, sign out...), so running one twice changes nothing. Anything that sends something
(a DM, an e-mail, an event re-run that notifies), creates paid resources or moves money is never replayed from here:
money is reconciled by hand with `agora.ops.money_inventory`, the rest is re-done by its owner. A row whose `key` has
a newer pending or done row (the same intent was enqueued again and ran) is refused too, so a replay never repeats
work that already happened. Only public core APIs are used (`sideeffects.replay_dead`); telling isolated (money)
handlers apart would need a public `sideeffects.is_isolated(kind)` (requested in the handoff), which the allowlist
makes unnecessary here.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import release, sideeffects
from agora.core.auth import Principal
from agora.core.errors import Conflict, NotFound
from agora.core.sideeffects import SideEffect

from . import service

# Kinds whose handlers are idempotent state changes (safe to run again). Keep this list short and reviewed.
REPLAYABLE = frozenset({
    "chat.add_members", "chat.add_channel_members", "chat.remove_channel_members",
    "moderation.chat_block", "moderation.feed_block", "moderation.chat_deactivate", "moderation.feed_suspend",
    "profile.mirror", "account.member_role", "account.feed_privacy", "account.remote_state",
    "reconcile.group_channel", "chatfilter.hide_message", "bridge.remove_content",
    "security.engine_signout", "security.keycloak_logout_all",
})


def _money_prefixes() -> set[str]:
    mods = json.loads(release.DEFAULT_MANIFEST.read_text()).get("modules", {})
    return {n for n, e in mods.items() if e.get("money")}


def is_money_kind(kind: str) -> bool:
    return kind.split(".", 1)[0] in _money_prefixes()


def replayable(kind: str) -> bool:
    return kind in REPLAYABLE and not is_money_kind(kind)


def dead_counts(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(SideEffect.kind, func.count(), func.min(SideEffect.created_at))
                      .where(SideEffect.status == "dead").group_by(SideEffect.kind).order_by(SideEffect.kind)).all()
    return [{"kind": k, "dead": int(n), "oldest_at": service_iso(oldest), "replayable": replayable(k)}
            for k, n, oldest in rows]


_ERROR_CLASS = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,79}")
_FIXED_ERRORS = {"held: module off", "no handler registered"}


def _error_name(text: str | None) -> str:
    """The error class (what core stores) or one of core's fixed notes; anything else is withheld."""
    text = text or ""
    return text if text in _FIXED_ERRORS or _ERROR_CLASS.fullmatch(text) else ("other" if text else "")


def dead_items(db: Session, kind: str, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.scalars(select(SideEffect).where(SideEffect.status == "dead", SideEffect.kind == kind)
                      .order_by(SideEffect.created_at, SideEffect.id).limit(min(max(limit, 1), 200)))
    return [{"id": r.id, "created_at": service_iso(r.created_at), "attempts": r.attempts,
             "error": _error_name(r.last_error)} for r in rows]


def service_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def replay(db: Session, p: Principal, row_id: str) -> dict[str, Any]:
    row = db.get(SideEffect, row_id)
    if row is None or row.status != "dead":
        raise NotFound("no dead-lettered item with that id")
    if is_money_kind(row.kind):
        raise Conflict("Money side effects are quarantined: a dead money item has an ambiguous provider state and must "
                       "be reconciled by hand (agora.ops.money_inventory), not replayed here.")
    if row.kind not in REPLAYABLE:
        raise Conflict("This kind is not replayable from here: running it again could send or create something twice. "
                       "Re-do the action from where it started.")
    if row.key and db.scalar(select(SideEffect.id).where(
            SideEffect.key == row.key, SideEffect.id != row.id, SideEffect.status.in_(("pending", "done")),
            SideEffect.created_at >= row.created_at)):
        raise Conflict("The same action was queued again after this one failed; it is not replayed twice.")
    service.record(db, p, "staffaudit.outbox_replay", (), ("side_effect", row.id), row.kind)
    sideeffects.replay_dead(db, [row.id])
    return {"id": row.id, "kind": row.kind, "status": "pending"}
