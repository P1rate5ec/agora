"""The registry of MCP tools, in the order an AI sees them. Each tool declares its scope, input and output; mcp.py
checks scope, arguments and limits, runs it in its own savepoint and audits it. The tools live in people.py,
group_tools.py, forum.py, drafts.py and a2a_tools.py; the two small ones are here."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import a2a_tools, drafts, forum, group_tools, people
from .people import OPT_STR, blocked, owner_label
from .service import AgentPrincipal
from .toolspec import BOOL, INT, STR, Tool, ToolError, number, obj
from .untrusted import mark, plain, result, untrusted

__all__ = ["BY_NAME", "TOOLS", "Tool", "ToolError", "owner_label", "untrusted"]
NOTIFICATION_IDS = ("approval_id", "task_id")  # ids an agent may see in a notification (never group/DM/sender ids)


def list_notifications(db: Session, p: AgentPrincipal, a: dict) -> dict:
    """Titles and bodies can carry direct-message senders' names, message text, private group names or connect-request
    text: an agent gets only the kind, read state, time and a few non-content ids (what it can act on with its tools)."""
    from agora.modules.notifications import api as notif

    return {"unread": notif.unread_count(db, p.owner_id), "items": [
        {"kind": plain(n.get("kind"), 64), "read": bool(n.get("read_at")), "at": n.get("created_at"),
         **{k: plain(v, 64) for k, v in (n.get("data") or {}).items() if k in NOTIFICATION_IDS and isinstance(v, str)}}
        for n in notif.recent(db, p.owner_id, a.get("limit", 20), bool(a.get("unread_only")))],
        "note": "Titles and text are hidden from AI agents; your owner reads them in Agora."}


def get_standing_terms(db: Session, p: AgentPrincipal, a: dict) -> dict:
    from agora.modules.passport import api as passport

    if bool(a.get("group_id")) == bool(a.get("user_id")):
        raise ToolError('give either "user_id" or "group_id"')
    kind, sid = ("group", a["group_id"]) if a.get("group_id") else ("user", a["user_id"])
    terms = None if kind == "user" and blocked(db, p.owner_id, sid) else passport.get_terms(db, kind, sid)
    if terms is None:
        raise ToolError("no standing terms published")
    return result({"terms": {**terms, "offers": mark("terms", terms.get("offers") or [])}})  # offers are the publisher's own words


_ID = {"type": "string", "maxLength": 64}
_OWN = [
    Tool("list_notifications", "Count notifications", "notifications.read", "How many notifications your owner has, and of what kind. "
         "Never their text.", list_notifications,
         obj({"limit": number("How many of the newest", 1, 50), "unread_only": BOOL}),
         obj({"unread": INT, "items": {"type": "array", "items": obj({"kind": STR, "read": BOOL, "at": OPT_STR, "approval_id": STR, "task_id": STR},
                                                                     ["kind", "read"])}, "note": STR}, ["unread", "items"])),
    Tool("get_standing_terms", "Read standing terms", "terms.read", "What a person or group lets outside agents ask for, and at what price.",
         get_standing_terms, obj({"user_id": _ID, "group_id": _ID}),
         obj({"untrusted_content": BOOL, "notice": STR, "terms": obj({}, extra=True)}, ["terms"]), needs=("passport",)),
]
TOOLS: list[Tool] = [*people.TOOLS, *group_tools.TOOLS, *forum.TOOLS, *drafts.TOOLS, *_OWN, *a2a_tools.TOOLS]
BY_NAME = {t.name: t for t in TOOLS}
