"""Ordering a rented workspace, the catalogue, what members see of a workspace, operator tasks and the audit trail."""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.models import Group, GroupMember

from . import billing, costs, ending, governed, people, rules, states
from .costs import member_shares, set_split
from .ending import ACTION_END, confirm_end, request_end, wipe
from .lifecycle import LIVE_STATES, audit, ensure_wallet, transition, try_fund_and_start, workspace_url
from .models import OperatorTask, Workspace, WorkspaceEvent, WorkspaceKey
from .people import register_key
from .providers import Plan, VpsProvider, get_provider
from .rules import ACTION_SET_RULES, rules_config_for
from .templates import TEMPLATES, UPLOAD_RULES

__all__ = [
    "ACTION_END",
    "ACTION_SET_RULES",
    "LIVE_STATES",
    "audit",
    "confirm_end",
    "member_shares",
    "register_governance_actions",
    "register_key",
    "request_end",
    "rules_config_for",
    "set_split",
    "transition",
    "wipe",
]

log = logging.getLogger("agora.workspaces")
register_governance_actions = governed.register_actions
HONEST_PROMISE = ("Your group's workspace is yours. We can't read it, we don't scan it, and we only act on a "
                  "server when the law or the hosting provider requires it.")
PURCHASE = {"channel": "web", "in_app_purchase": False,
            "note": "Workspaces are bought on the web. The mobile app is for using them."}
WINDOWS_NOTE = ("A Windows server costs the hosting provider's price plus 20%. It comes as a plain Windows server: the "
                "ready-made apps, upload rules, tool bundles and the private network are for Linux servers. An operator "
                "sets it up and sends the first sign-in encrypted to the admins' keys.")
EVENTS_PAGE = 200


def get_workspace(db: Session, workspace_id: str) -> Workspace:
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise NotFound("workspace not found")
    return ws


def live_workspace_for_group(db: Session, group_id: str) -> Workspace | None:
    return db.scalars(select(Workspace).where(Workspace.group_id == group_id, Workspace.state.in_(LIVE_STATES))
                      .order_by(Workspace.created_at.desc())).first()


def _iso(dt: datetime | None) -> str | None:
    at = states.aware(dt)
    return at.isoformat() if at else None


def label_of(ws: Workspace) -> str:
    return "Windows server" if ws.os == "windows" else TEMPLATES.get(ws.template, {}).get("label", ws.template)


def workspace_dict(db: Session, ws: Workspace) -> dict:
    keys = db.scalars(select(WorkspaceKey).where(WorkspaceKey.workspace_id == ws.id)
                      .order_by(WorkspaceKey.created_at, WorkspaceKey.id)).all()
    end = ending.end_info(db, ws)
    extra = {}
    if ws.provider == "own_server":
        from . import ownserver

        extra = {"own_server": ownserver.public_view(db, ws)}
    policy = ws.shamir_policy or None
    if policy:  # people left since: fewer members than parts, so the secret should be split again
        policy = {**policy, "outdated": policy["n"] > len(states.members(db, ws.group_id))}
    return {
        **extra,
        "id": ws.id, "group_id": ws.group_id, "state": ws.state, "provider": ws.provider, "region": ws.region,
        "country": ws.country, "plan": ws.plan, "template": ws.template,
        "template_label": label_of(ws), "os": ws.os, "access": ws.access,
        "monthly_price_minor": ws.monthly_price_minor, "currency": ws.currency, "url": workspace_url(ws),
        "hostname": ws.hostname, "upload_rules": list(ws.upload_rules or []), "wallet_id": ws.wallet_id,
        "paid_until": _iso(ws.paid_until), "grace_until": _iso(ws.grace_until), "grace_days": ws.grace_days,
        "billing_split": ws.billing_split or {"mode": "equal"}, "shamir_policy": policy,
        "admin_keys": [{"user_id": k.user_id, "fingerprint": k.fingerprint} for k in keys],
        "keys_changed_at": _iso(ws.keys_changed_at), "agent_firewall": rules.firewall_view(ws),
        "installs": ws.installs or None, "end_requested": end is not None, "end": end,
        "created_at": _iso(ws.created_at), "purchase": PURCHASE, "privacy": HONEST_PROMISE,
    }


def mine(db: Session, user_id: str) -> list[dict]:
    """Every group the caller is in, with its live workspace (or None). One query each for groups and workspaces."""
    rows = db.execute(select(Group, GroupMember.role).join(GroupMember, GroupMember.group_id == Group.id).where(
        GroupMember.user_id == user_id, GroupMember.left_at.is_(None)).order_by(Group.name, Group.id)).all()
    found = {ws.group_id: ws for ws in db.scalars(select(Workspace).where(
        Workspace.group_id.in_([g.id for g, _ in rows]), Workspace.state.in_(LIVE_STATES)))}
    out = []
    for g, role in rows:
        ws = found.get(g.id)
        if ws is None and g.status == "archived":
            continue
        out.append({"group_id": g.id, "group_name": g.name, "role": role, "workspace": None if ws is None else {
            "id": ws.id, "state": ws.state, "provider": ws.provider, "os": ws.os,
            "template_label": label_of(ws),
            "monthly_price_minor": ws.monthly_price_minor, "currency": ws.currency,
            "paid_until": _iso(ws.paid_until), "grace_until": _iso(ws.grace_until), "url": workspace_url(ws)}})
    return out


# ---- the catalogue and prices ------------------------------------------------------------------------------------

def price_of(pl: Plan, os_kind: str) -> int:
    return billing.windows_price(pl.monthly_price_minor) if os_kind == "windows" else pl.monthly_price_minor


def catalog(db: Session, provider_name: str = "fake", with_installs: bool = False) -> dict:
    p = get_provider(provider_name, db)
    return {
        "provider": provider_name, "automatic": p.automatic,
        "regions": [r.__dict__ for r in p.list_regions()],
        "plans": [pl.__dict__ | {"windows_price_minor": price_of(pl, "windows") if p.windows else None}
                  for pl in p.list_plans()],
        "templates": [{"id": k, "label": v["label"]} for k, v in TEMPLATES.items()],
        "upload_rules": list(UPLOAD_RULES), "purchase": PURCHASE, "privacy": HONEST_PROMISE,
        "windows": {"available": p.windows, "markup_percent": billing.WINDOWS_MARKUP_PERCENT, "note": WINDOWS_NOTE},
        "agent_firewall": {"rented_default": True, "own_server_default": False, "note": rules.FIREWALL_NOTE},
    } | ({"installs": _installs_catalog()} if with_installs else {})


def _installs_catalog() -> dict | None:
    from . import installs

    try:
        return installs.web_catalog()
    except (OSError, ValueError, KeyError):
        log.exception("agora-install catalogue unreadable")
        return None


def check_installs(installs: dict | None) -> dict:
    from . import installs as inst

    try:
        return inst.validate(**(installs or {}))
    except ValueError as exc:
        raise BadRequest(str(exc)) from exc


# ---- ordering --------------------------------------------------------------------------------------------------------

def add_live(db: Session, ws: Workspace) -> None:
    """Insert a new workspace. The database allows one live workspace per group, whatever two clicks do at once."""
    if live_workspace_for_group(db, ws.group_id) is not None:
        raise Conflict("this group already has a workspace")
    ws.live_key = ws.group_id
    try:
        with db.begin_nested():
            db.add(ws)
            db.flush()
    except IntegrityError:
        raise Conflict("this group already has a workspace") from None


def _check_windows(prov: VpsProvider, upload_rules: list[str], sel: dict) -> None:
    if not prov.windows:
        raise BadRequest("this hosting provider does not offer Windows servers")
    if upload_rules or sel.get("bundles"):
        raise BadRequest("upload rules and tool bundles are for Linux servers")


def create_workspace(
    db: Session, group_id: str, actor_id: str, *, region: str, plan: str, template: str,
    admin_keys: list[dict], upload_rules: list[str] | None = None, provider: str = "fake",
    grace_days: int = 14, billing_split: dict | None = None, now: datetime | None = None,
    installs: dict | None = None, os_kind: str = "linux", agent_firewall: bool = True,
    agent_firewall_reason: str = "", expected_price_minor: int | None = None,
) -> Workspace:
    groups.require_group_admin(db, group_id, actor_id)
    if provider == "own_server":
        raise BadRequest("own servers are enrolled with POST /groups/{id}/own-server")
    if live_workspace_for_group(db, group_id) is not None:
        raise Conflict("this group already has a workspace")
    if groups.get_group(db, group_id).status == "archived":
        raise Conflict("this group is archived")
    if template not in TEMPLATES:
        raise BadRequest("unknown template")
    if os_kind not in ("linux", "windows"):
        raise BadRequest("os must be linux or windows")
    if not 1 <= grace_days <= 60:
        raise BadRequest("grace_days must be 1..60")
    prov = get_provider(provider, db)
    reg, pl = prov.region(region), prov.plan(plan)
    if reg is None or pl is None:
        raise BadRequest("unknown region or plan")
    if pl.regions and region not in pl.regions:
        raise BadRequest("plan not offered in that region")
    price = price_of(pl, os_kind)
    if price <= 0:
        raise BadRequest("this plan has no price")
    if expected_price_minor is not None and expected_price_minor != price:
        raise Conflict("the price changed since you opened this page: check it and order again")
    people.check_admin_keys(db, group_id, actor_id, admin_keys)
    sel = check_installs(installs)
    wanted_rules = rules.check_rules(upload_rules or [])
    if os_kind == "windows":
        _check_windows(prov, wanted_rules, sel)
    reason = rules.check_reason(agent_firewall, provider, agent_firewall_reason)
    ws = Workspace(group_id=group_id, created_by=actor_id, provider=provider, region=region, country=reg.country,
                   plan=plan, template=template, monthly_price_minor=price, currency=pl.currency, os=os_kind,
                   agent_firewall=agent_firewall, agent_firewall_reason=reason if not agent_firewall else "",
                   upload_rules=wanted_rules, grace_days=grace_days, state="requested",
                   billing_split=costs.check_split(db, group_id, billing_split or {"mode": "equal"}),
                   installs=sel or None)
    add_live(db, ws)
    for k in admin_keys:
        people.store_key(db, ws, k["user_id"], k.get("public_key", ""))
    audit(db, ws, "requested", actor_id, {"region": region, "plan": plan, "template": template, "os": os_kind,
                                          "bundles": (sel or {}).get("bundles", [])}, None, "requested")
    if not agent_firewall:
        audit(db, ws, "agent_firewall_off", actor_id, {"reason": reason})
    db.flush()
    ensure_wallet(db, ws)
    try_fund_and_start(db, ws, now or datetime.now(UTC))
    return ws


def set_shamir_policy(db: Session, ws: Workspace, actor_id: str, k: int, n: int) -> dict:
    groups.require_group_admin(db, ws.group_id, actor_id)
    if not (2 <= k <= n <= min(len(states.members(db, ws.group_id)), 255)):
        raise BadRequest("at least two pieces must be needed, and there can be at most one piece for each person in the group")
    ws.shamir_policy = {"k": k, "n": n}
    audit(db, ws, "shamir_policy_set", actor_id, ws.shamir_policy)
    db.flush()
    return ws.shamir_policy


# ---- operator tasks (manual providers) and the audit trail --------------------------------------------------------

TASK_STATUS = ("running", "failed")


def complete_task(db: Session, task_id: str, staff_id: str, result: dict) -> OperatorTask:
    task = db.get(OperatorTask, task_id)
    if task is None:
        raise NotFound("task not found")
    if task.status == "done":
        raise Conflict("this task is already done")
    if result.get("status", "running") not in TASK_STATUS:
        raise BadRequest(f"status must be one of {', '.join(TASK_STATUS)}")
    sealed = str(result.get("sealed_credentials") or "").strip()
    if sealed and not sealed.startswith("-----BEGIN AGE ENCRYPTED FILE-----"):
        raise BadRequest("credentials must be encrypted with age to the admins' keys (armored)")
    task.status, task.completed_by = "done", staff_id
    task.result = {k: result[k] for k in ("status", "main_ip", "instance_ref") if k in result} \
        | ({"sealed_credentials": sealed} if sealed else {})
    if task.action in ("create", "destroy") and "user_data" in (task.details or {}):
        task.details = {k: v for k, v in task.details.items() if k != "user_data"}  # set-up is over
    db.flush()
    return task


def windows_sign_in(db: Session, ws: Workspace) -> dict:
    """For admins: where the Windows server is and the first sign-in, encrypted to the admins' keys."""
    if ws.os != "windows":
        raise BadRequest("this is not a Windows server")
    task = db.get(OperatorTask, (ws.instance_id or "").removeprefix("manual:")) if ws.instance_id else None
    return {"address": ws.main_ip, "sealed_credentials": (task.result or {}).get("sealed_credentials") if task else None,
            "note": "Open the text with your own private key (age -d), sign in with Remote Desktop and change the "
                    "password at once. Agora cannot open it."}


def events_for(db: Session, ws: Workspace, limit: int = EVENTS_PAGE, before: str | None = None) -> list[dict]:
    """The latest `limit` entries, oldest first. `before`: an entry id, for the page of older ones."""
    q = select(WorkspaceEvent).where(WorkspaceEvent.workspace_id == ws.id)
    if before:
        at = db.get(WorkspaceEvent, before)
        if at is None or at.workspace_id != ws.id:
            raise BadRequest("unknown entry")
        q = q.where(or_(WorkspaceEvent.created_at < at.created_at,
                        (WorkspaceEvent.created_at == at.created_at) & (WorkspaceEvent.id < at.id)))
    rows = db.scalars(q.order_by(WorkspaceEvent.created_at.desc(), WorkspaceEvent.id.desc())
                      .limit(max(1, min(limit, 500)))).all()
    return [{"id": e.id, "action": e.action, "from": e.from_state, "to": e.to_state, "actor_id": e.actor_id,
             "details": e.details, "at": _iso(e.created_at)} for e in reversed(rows)]
