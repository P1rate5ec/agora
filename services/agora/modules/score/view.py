"""What each side sees of a proposal. The other side's files are never listed or counted: only "ready" or not."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.groups import groups_of, is_member

from . import ground, sheet
from .models import ScoreProposal
from .parties import SIDES, Names, admins, group_of

LIST_LIMIT = 100


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt  # noqa: UP017


def iso(dt: datetime | None) -> str | None:
    return aware(dt).isoformat() if dt else None  # type: ignore[union-attr]


def released(p: ScoreProposal) -> bool:
    return p.status in ("released", "wiped") and p.sheet is not None


def side_ready(p: ScoreProposal, group_id: str) -> bool:
    from .scorer import get_scorer

    files = (p.files or {}).get(group_id) or []
    if not files:
        return bool((p.manifests or {}).get(group_id))  # listed before file lists were kept
    scorer = get_scorer()
    if not hasattr(scorer, "score_on_ground"):
        return True
    if group_id == p.model_group_id and getattr(scorer, "entrypoint", None) not in [f["name"] for f in files]:
        return False
    return all(f["staged"] for f in files)


def _room(db: Session, p: ScoreProposal) -> tuple[dict, bool]:
    """The sheet's export, and whether the room is closed while its files are not confirmed erased yet."""
    if not p.session_id:
        return {}, False
    room = ground.call(db, "session_status", p.session_id)
    export = next((e for e in room["exports"] if p.export_id and e["export_id"] == p.export_id), {})
    return export, room["status"] == "wiping"


class Roles:
    """What one viewer is in each group, asked once per group however many proposals are listed."""

    def __init__(self, db: Session, user_id: str | None) -> None:
        self.db, self.user_id = db, user_id
        self._member: dict[str, bool] = {}
        self._admin: dict[str, bool] = {}

    def member(self, gid: str) -> bool:
        if gid not in self._member:
            self._member[gid] = bool(self.user_id) and is_member(self.db, gid, self.user_id or "")
        return self._member[gid]

    def admin(self, gid: str) -> bool:
        if gid not in self._admin:
            self._admin[gid] = bool(self.user_id) and self.user_id in admins(self.db, gid)
        return self._admin[gid]


def to_dict(db: Session, p: ScoreProposal, user_id: str | None, names: Names | None = None,
            roles: Roles | None = None) -> dict:
    names = names or Names(db, [p])
    ids = {s: group_of(p, s) for s in SIDES}
    roles = roles or Roles(db, user_id)
    your_side = next((s for s in SIDES if roles.member(ids[s])), None)
    acting = [s for s in SIDES if roles.admin(ids[s])]
    can_act = len(acting) == 1
    export, erasing = _room(db, p)
    signed = set(export.get("signed_by_groups", []))
    ready = {s: side_ready(p, ids[s]) for s in SIDES}
    waiting: list[str] = []
    if erasing:
        pass  # nobody can add, run or sign anything in a closed room
    elif p.status == "proposed":
        waiting = [s for s in SIDES if ids[s] not in (p.approvals or {})]
    elif p.status == "open":
        waiting = [s for s in SIDES if not ready[s]] or list(SIDES)  # all files in: either side may start the run
    elif p.status == "scored":
        waiting = [s for s in SIDES if ids[s] not in signed]
    show = released(p)  # the numbers open for both groups at once, after both signed; until then only the hash
    mine = acting[0] if can_act else None
    return {
        "id": p.id, "title": p.title, "model_group_id": p.model_group_id, "data_group_id": p.data_group_id,
        "model_group_name": names.name(p, "model", your_side), "data_group_name": names.name(p, "data", your_side),
        "metrics": p.metrics, "schema": p.sheet_schema, "max_bits": sheet.max_bits(p.sheet_schema),
        "visibility": p.visibility, "status": p.status, "approved_by_groups": sorted(p.approvals or {}),
        "session_id": p.session_id, "ready": ready, "all_ready": all(ready.values()),
        "my_files": (p.files or {}).get(ids[your_side], []) if your_side else [],
        "sheet": p.sheet if show else None, "sheet_sha256": p.sheet_sha256 if show or (p.status == "scored" and acting) else None,
        "signed_by_groups": sorted(signed), "seal_id": export.get("seal_id") if released(p) else None,
        "released_at": export.get("released_at") if released(p) else None, "released": released(p),
        "attempts": p.attempts or 0, "price_minor": p.price_minor, "currency": p.currency, "deal_id": p.deal_id,
        "created_at": iso(p.created_at), "expires_at": iso(p.expires_at), "proposed_by_me": user_id == p.proposed_by,
        "asked_by_group": p.asked_by, "your_side": your_side, "can_act": can_act, "waiting_for": waiting,
        "your_turn": bool(mine and mine in waiting), "erasing": erasing,
    }


def list_for(db: Session, user_id: str) -> list[dict]:
    """The caller's proposals, newest first (at most 100)."""
    from .service import shown_to

    gids = {g.id for g in groups_of(db, user_id)}
    if not gids:
        return []
    rows = db.execute(select(ScoreProposal).where(or_(ScoreProposal.model_group_id.in_(gids),
                                                      ScoreProposal.data_group_id.in_(gids)))
                      .order_by(ScoreProposal.created_at.desc(), ScoreProposal.id).limit(LIST_LIMIT)).scalars().all()
    rows = [p for p in rows if any(g in gids and shown_to(p, g) for g in (p.model_group_id, p.data_group_id))]
    names = Names(db, rows)
    roles = Roles(db, user_id)
    return [to_dict(db, p, user_id, names, roles) for p in rows]


def public_dict(p: ScoreProposal) -> dict:
    return {"id": p.id, "title": p.title, "metrics": p.metrics, "schema": p.sheet_schema, "sheet": p.sheet,
            "sheet_sha256": p.sheet_sha256}
