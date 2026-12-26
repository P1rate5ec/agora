"""Installed signed skills: working methods a group or a member chose for their AI (module `signedskills`).

A skill's text changes HOW the assistant works, never what it may do: it goes into `messages` as an untrusted block
(`prompting.build_messages(skills=...)`), its `allowed_tools` and `granted_scopes` are ignored because the built-in
agents have no tools, and only versions the skills module still vouches for are returned to us.
"""
from __future__ import annotations

import logging

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import Agent

log = logging.getLogger("agora.agents")
MAX_SKILLS = 3


def installed(db: Session, kind: str, target_id: str) -> list[dict]:
    """[{name, version, instructions}] at most MAX_SKILLS; [] when the module is missing, switched off or failing (the
    assistant then simply works without them)."""
    try:
        from agora.modules.signedskills import api as skills_api

        rows = skills_api.installed_skills(db, kind, target_id)
    except (ImportError, HTTPException):
        return []
    except Exception:
        log.exception("installed skills could not be read")
        return []
    out = []
    for r in rows or []:
        text = str(r.get("instructions") or "").strip()
        if text:
            out.append({"name": str(r.get("name") or "Skill")[:120], "version": str(r.get("version") or ""), "instructions": text})
    return out[:MAX_SKILLS]


def for_agent(db: Session, agent: Agent) -> list[dict]:
    if agent.kind == "group_assistant" and agent.group_id:
        return installed(db, "group", agent.group_id)
    return installed(db, "agent", agent.user_id)
