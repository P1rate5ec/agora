"""What members see. Two rules: the other group's files are a count (plus the names it chose to show), and what a
program wrote stays vague until both groups signed. A name, an exact size or a fingerprint chosen by a program that has
seen both sides' files can itself carry something out of the room."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import Group, GroupMember, User

from .common import is_open, iso, sides
from .config import ng_settings, upload_limit_bytes
from .models import AuditEntry, ExportRequest, GroundRun, GroundSession, ManifestItem

DURATION_STEP_MS = 10_000
BANDS = ((10_000, "under 10 KB"), (100_000, "under 100 KB"), (1_000_000, "under 1 MB"), (10_000_000, "under 10 MB"))


def size_band(size: int | None) -> str:
    return next((label for cap, label in BANDS if (size or 0) < cap), "10 MB or more")


def _by_session(rows: Iterable[Any]) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        out[r.session_id].append(r)
    return out


def status_of(s: GroundSession) -> str:
    """A room past its expiry is closed for everyone although the job has not wiped it yet."""
    return "wiping" if s.status == "open" and not is_open(s) else s.status


def _result_labels(runs: Iterable[GroundRun]) -> dict[str, dict]:
    """{export_id: {"name", "size", "run_total", "run_id"}} of run outputs, the name only when both groups agreed on it
    before. Before release only a band of the run's total size is shown: one band per file could spell something."""
    out = {}
    for r in runs:
        agreed = set(r.output_files or [])
        total = sum(o.get("size") or 0 for o in r.outputs or [])
        for n, o in enumerate(r.outputs or [], 1):
            out[o.get("export_id")] = {"name": o["name"] if o["name"] in agreed else f"Result {n}",
                                       "real_name": o["name"], "size": o.get("size"), "run_total": total,
                                       "run_id": r.id}
    return out


def _signed(given: dict | None) -> list[str]:
    return sorted((given or {}).keys())


def export_view(e: ExportRequest, labels: dict[str, dict], viewer_id: str | None = None, room_open: bool = True) -> dict:
    """`viewer_id`: a member is looking, so who asked is only told when it was that member (the other group's people
    are not listed anywhere). `room_open`: a wiped room holds no results any more."""
    out = labels.get(e.id)
    hidden = (out is not None or e.run_id is not None) and e.status != "released"
    name = (out["real_name"] if out and not hidden else out["name"] if out else "Result") if (out or e.run_id) \
        else e.artifact_name
    size = out["size"] if out else None
    return {"export_id": e.id, "session_id": e.session_id, "run_id": e.run_id,
            "requested_by": e.requested_by if viewer_id in (None, e.requested_by) else None,
            "artifact_name": name, "sha256": None if hidden else e.sha256, "summary": e.summary, "status": e.status,
            "size": None if hidden else size, "size_band": size_band(out["run_total"]) if out else None,
            "downloadable": bool(e.status == "released" and out and room_open), "signed_by_groups": _signed(e.signatures),
            "seal_id": e.seal_id, "released_at": iso(e.released_at), "created_at": iso(e.created_at)}


def export_dict(db: Session, e: ExportRequest, viewer_id: str | None = None) -> dict:
    runs = [r for r in [db.get(GroundRun, e.run_id)] if r is not None] if e.run_id else []
    room = db.get(GroundSession, e.session_id)
    return export_view(e, _result_labels(runs), viewer_id, room is not None and is_open(room))


def _roles(db: Session, user_id: str | None) -> dict[str, str]:
    if not user_id:
        return {}
    return {g: r for g, r in db.execute(select(GroupMember.group_id, GroupMember.role).where(
        GroupMember.user_id == user_id, GroupMember.left_at.is_(None))).all()}


def _shown_names(db: Session, sessions: list[GroundSession], mine: dict[str, str]) -> dict[str, dict[str, str | None]]:
    """{session id: {group id: name}}. Until it accepts, a private group's name is not told to the proposer."""
    from agora.modules.groups import api as groups_api

    ids = {g for s in sessions for g in sides(s)}
    names = {g: n for g, n in db.execute(select(Group.id, Group.name).where(Group.id.in_(ids))).all()} if ids else {}
    out = {}
    for s in sessions:
        show = {s.group_a_id}
        if s.group_b_id and (s.accepted_b_by or s.group_b_id in mine or groups_api.is_public(db, s.group_b_id)):
            show.add(s.group_b_id)
        out[s.id] = {g: names.get(g) if g in show else None for g in sides(s)}
    return out


def session_views(db: Session, sessions: list[GroundSession], user_id: str | None = None,
                  viewer_group: str | None = None) -> list[dict]:
    """A fixed number of queries for any number of sessions."""
    if not sessions:
        return []
    ids = [s.id for s in sessions]
    mine = _roles(db, user_id)
    is_agent = bool(user_id and db.execute(select(User.is_agent).where(User.id == user_id)).scalar())
    items = _by_session(db.execute(select(ManifestItem).where(ManifestItem.session_id.in_(ids))
                                   .order_by(ManifestItem.created_at, ManifestItem.id)).scalars())
    exports = _by_session(db.execute(select(ExportRequest).where(ExportRequest.session_id.in_(ids))
                                     .order_by(ExportRequest.created_at, ExportRequest.id)).scalars())
    runs = _by_session(db.execute(select(GroundRun).where(GroundRun.session_id.in_(ids))).scalars())
    names = _shown_names(db, sessions, mine)
    openers = {u: n for u, n in db.execute(select(User.id, User.display_name).where(
        User.id.in_({s.opened_by for s in sessions}))).all()}
    cfg = ng_settings()
    return [_session_view(s, items[s.id], exports[s.id], runs[s.id], names[s.id], openers.get(s.opened_by), mine,
                          user_id, viewer_group, is_agent, cfg) for s in sessions]


def _session_view(s: GroundSession, items: list[ManifestItem], exports: list[ExportRequest], runs: list[GroundRun],
                  names: dict[str, str | None], opener: str | None, mine: dict[str, str], user_id: str | None,
                  viewer_group: str | None, is_agent: bool, cfg: Any) -> dict:
    my_groups = [g for g in sides(s) if g in mine] or ([viewer_group] if viewer_group else [])
    admin_of = [g for g in my_groups if mine.get(g) == "admin"] if not is_agent else []
    # A managed room is decided in the module that opened it (router._own_room), so nothing waits for anyone here.
    decide = admin_of[0] if len(admin_of) == 1 and len(my_groups) == 1 and not s.managed else None
    invited = bool(user_id) and s.status == "proposed" and s.invited_user_id == user_id
    labels = _result_labels(runs)
    counts, staged = {g: 0 for g in sides(s)}, {g: 0 for g in sides(s)}
    for it in items:
        counts[it.group_id] = counts.get(it.group_id, 0) + 1
        staged[it.group_id] = staged.get(it.group_id, 0) + (it.staged_at is not None)
    out = {
        "session_id": s.id, "group_a_id": s.group_a_id, "group_b_id": s.group_b_id or None, "opened_by": s.opened_by,
        "opened_by_name": opener, "purpose": s.purpose, "meta": s.meta or {}, "status": status_of(s),
        "accepted": {g: (s.accepted_a_by if g == s.group_a_id else s.accepted_b_by) is not None for g in sides(s)},
        "groups": [{"group_id": g, "name": names.get(g), "mine": g in my_groups,
                    "slot": "a" if g == s.group_a_id else "b"} for g in sides(s)],
        "provider": s.provider, "attested": s.attested, "ttl_days": s.ttl_days, "run_approval": s.run_approval,
        "managed": s.managed, "created_at": iso(s.created_at),
        "opened_at": iso(s.opened_at), "expires_at": iso(s.expires_at), "wiped_at": iso(s.wiped_at),
        "wipe_reason": s.wipe_reason, "wipe_seal_id": s.wipe_seal_id, "manifest_counts": counts,
        "staged_counts": staged, "exports": [export_view(e, labels, user_id, is_open(s)) for e in exports],
        "my_group_ids": my_groups, "i_am_admin": bool(admin_of), "decides_for": decide, "invited": invited,
        "waiting_for_me": _waiting(s, exports, runs, decide, invited),
        "limits": {"max_file_bytes": upload_limit_bytes(cfg), "max_timeout_s": cfg.max_timeout_s, "timeout_s": cfg.timeout_s,
                   "max_output_files": cfg.max_output_files, "memory_mb": cfg.memory_mb},
    }
    if my_groups:
        out["my_manifest"] = [{"item_id": i.id, "group_id": i.group_id, "name": i.name, "sha256": i.sha256,
                               "seal_id": i.seal_id, "size": i.size, "in_room": i.staged_at is not None,
                               "name_shared": i.name_shared} for i in items if i.group_id in my_groups]
        out["other_names"] = [i.name for i in items if i.group_id not in my_groups and i.name_shared]
    return out


def _waiting(s: GroundSession, exports: list[ExportRequest], runs: list[GroundRun], decide: str | None,
             invited: bool) -> list[str]:
    """What this viewer's own decision is needed for."""
    if s.status == "proposed":
        return ["accept"] if invited or (decide and decide == s.group_b_id) else []
    if not decide or not is_open(s):
        return []
    out = []
    if any(r.status == "proposed" and decide not in (r.approvals or {}) for r in runs):
        out.append("approve")
    if any(e.status == "pending" and decide not in (e.signatures or {}) for e in exports):
        out.append("sign")
    return out


def _coarse_ms(ms: int | None) -> int | None:
    return None if ms is None else -(-ms // DURATION_STEP_MS) * DURATION_STEP_MS


def run_view(r: GroundRun, exports: dict[str, ExportRequest], my_groups: list[str], room_open: bool) -> dict:
    """For members: outputs masked until released, the running time in steps of ten seconds. The program picks its exit
    code, so a code other than 0 is not passed on: the status already says that it failed."""
    side = next(iter(sorted((r.approvals or {}).items(), key=lambda kv: str(kv[1].get("at")))), (None, {}))[0]
    labels = _result_labels([r])
    command = ["python", "program.py", *r.command[4:]] if r.program else r.command
    outputs = []
    for o in r.outputs or []:
        e = exports.get(o.get("export_id"))
        if e is not None:
            v = export_view(e, labels, room_open=room_open)
            outputs.append({k: v[k] for k in ("export_id", "sha256", "size", "size_band", "status", "downloadable",
                                              "signed_by_groups")} | {"name": v["artifact_name"]})
    return {"run_id": r.id, "session_id": r.session_id, "proposed_by_group": side,
            "requested_by": r.requested_by if side in my_groups else None, "command": command, "program": r.program,
            "summary": r.summary, "status": r.status, "exit_code": 0 if r.exit_code == 0 else None, "duration_ms": _coarse_ms(r.duration_ms),
            "timeout_s": r.timeout_s, "output_files": r.output_files, "approved_by_groups": _signed(r.approvals),
            "info": {k: v for k, v in (r.info or {}).items() if k in ("image", "limits", "note")},
            "outputs": outputs, "created_at": iso(r.created_at), "started_at": iso(r.started_at)}


def run_views(db: Session, runs: list[GroundRun], my_groups: list[str]) -> list[dict]:
    ids = [o.get("export_id") for r in runs for o in (r.outputs or [])]
    found = {e.id: e for e in db.execute(select(ExportRequest).where(ExportRequest.id.in_(ids))).scalars()} if ids else {}
    rooms = db.execute(select(GroundSession).where(GroundSession.id.in_({r.session_id for r in runs}))).scalars()
    live = {s.id for s in rooms if is_open(s)}
    return [run_view(r, found, my_groups, r.session_id in live) for r in runs]


def run_dict(r: GroundRun) -> dict:
    """For the calling MODULE's code (api.run_job, api.list_runs): real names, sizes and hashes. Never show these to a
    member before release; `run_view` is what members get."""
    return {"run_id": r.id, "session_id": r.session_id, "requested_by": r.requested_by, "command": r.command,
            "summary": r.summary, "status": r.status, "exit_code": r.exit_code, "duration_ms": r.duration_ms,
            "info": r.info or {}, "outputs": r.outputs or [], "created_at": iso(r.created_at)}


def audit_views(rows: list[AuditEntry], my_groups: list[str]) -> list[dict]:
    """The other group's people are shown as their group, not by id."""
    return [{"actor_id": a.actor_id if a.actor_id == "system" or a.group_id is None or a.group_id in my_groups else None,
             "group_id": a.group_id, "action": a.action, "data": a.data, "at": iso(a.created_at)} for a in rows]
