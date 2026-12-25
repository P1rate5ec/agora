"""Settings that take effect on the group's server only when an admin applies them there: upload rules (by vote) and
the agent firewall. Agora has no access to the server, so each answer says which command to run."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict
from agora.modules.moderation import api as moderation

from . import governed, states
from .models import Workspace
from .templates import UPLOAD_RULES, rules_config

ACTION_SET_RULES = "workspaces.set_upload_rules"
FIREWALL_NOTE = ("The agent firewall (wall-e) limits what AI agents running on the server may reach. The program is not "
                 "packaged yet: the server stores your choice and logs it, and agents run without the firewall until "
                 "it ships.")


def check_rules(rules: list[str]) -> list[str]:
    bad = [r for r in rules if r not in UPLOAD_RULES]
    if bad:
        raise BadRequest(f"unknown upload rules: {bad}")
    return sorted(set(rules))


def _changeable(ws: Workspace) -> None:
    if ws.state in (*states.FINISHED_STATES, "ending"):
        raise Conflict("this workspace has ended")
    if ws.os == "windows":
        raise Conflict("upload rules run on Linux servers only")


def apply_rules(db: Session, ws: Workspace, rules: list[str], actor_id: str | None, via: str) -> None:
    ws.upload_rules = check_rules(rules)
    states.audit(db, ws, "upload_rules_changed", actor_id, {"rules": ws.upload_rules, "via": via})
    states.notify_admins(db, ws, "workspaces.rules_changed", "New upload rules for the workspace",
                         "They take effect when an admin applies them on the server. The workspace page shows how.",
                         skip=actor_id)
    db.flush()


def change_rules(db: Session, ws: Workspace, actor_id: str, rules: list[str]) -> dict:
    groups.require_member(db, ws.group_id, actor_id)
    _changeable(ws)
    rules = check_rules(rules)
    if rules == sorted(ws.upload_rules or []):
        raise Conflict("these rules are already in place")
    gov = governed.governance()
    if gov is not None:
        proposal = gov.propose(db, ws.group_id, actor_id, ACTION_SET_RULES, {"workspace_id": ws.id, "rules": rules},
                               f"Workspace upload rules: {', '.join(rules) or 'none'}")
        states.audit(db, ws, "upload_rules_proposed", actor_id, {"rules": rules, "proposal_id": proposal.get("id")})
        return {"status": "proposed", "proposal": proposal}
    groups.require_group_admin(db, ws.group_id, actor_id)  # no governance: admins decide
    apply_rules(db, ws, rules, actor_id, "admin")
    return {"status": "applied", "rules": ws.upload_rules}


def on_rules_vote(db: Session, proposal: dict) -> dict:
    payload = proposal.get("payload") or {}
    ws = db.get(Workspace, str(payload.get("workspace_id", "")))
    if ws is None or ws.group_id != proposal.get("group_id"):
        return {"ok": False, "error": "no such workspace in this group"}
    if ws.state in (*states.FINISHED_STATES, "ending"):
        return {"ok": False, "error": "the workspace has ended"}
    apply_rules(db, ws, list(payload.get("rules") or []), None, f"vote:{proposal.get('id')}")
    return {"ok": True, "rules": ws.upload_rules}


def rules_config_for(ws: Workspace) -> dict:
    return {"path": "/etc/agora/upload-rules.json", "content": rules_config(list(ws.upload_rules or [])),
            "apply_with": "sudo agora-set-rules < upload-rules.json",
            "note": "Agora does not scan anything. These rules run on your group's server only."}


# ---- the agent firewall: on for rented servers unless an admin opts out (logged), offered but off on own ones --------

def firewall_default(provider: str) -> bool:
    return provider != "own_server"


def check_reason(on: bool, provider: str, reason: str) -> str:
    reason = " ".join(reason.split())[:300]
    if not on and firewall_default(provider) and not reason:
        raise BadRequest("say why the agent firewall is switched off (the group can read it)")
    if reason and not moderation.check_text(reason)[0]:
        raise BadRequest("please reword the reason")
    return reason


def firewall_view(ws: Workspace) -> dict:
    default = firewall_default(ws.provider)
    cmd = "sudo agora-install wall-e on" if ws.agent_firewall else \
        "sudo agora-install wall-e off" + (' --reason "switched off by a group admin in Agora"' if default else "")
    return {"on": ws.agent_firewall, "default": default, "reason": ws.agent_firewall_reason, "apply_with": cmd,
            "available": ws.os != "windows", "note": FIREWALL_NOTE}


def set_firewall(db: Session, ws: Workspace, actor_id: str, on: bool, reason: str = "") -> dict:
    groups.require_group_admin(db, ws.group_id, actor_id)
    _changeable(ws)
    reason = check_reason(on, ws.provider, reason)
    if on != ws.agent_firewall:
        ws.agent_firewall, ws.agent_firewall_reason = on, "" if on else reason
        states.audit(db, ws, "agent_firewall_on" if on else "agent_firewall_off", actor_id,
                     {} if on or not reason else {"reason": reason})
        db.flush()
    return firewall_view(ws)
