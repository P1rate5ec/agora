"""Drafts: things an AI writes for its owner. Nothing here goes out; each becomes a pending approval (agents module)
that the owner reads, may edit, and approves or rejects in Agora.

Group posts and connect requests are carried out by agents.approvals. Questions, answers and Home posts are carried
out here (`execute`, called for `agents.approval_approved` in the approver's transaction), through the owning module's
api.py, as the member, with a line saying AI helped."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.notify import notify

from . import forum
from .group_tools import GROUP_ID, TOPIC, granted_group, moderate, topic_of
from .people import NOT_AVAILABLE, USER_ID, person
from .service import AgentPrincipal
from .toolspec import STR, Tool, ToolError, obj, offers, text
from .untrusted import quiet

log = logging.getLogger("agora.byoagent")
MARK = "\n\n(Drafted with AI, approved by the author)"
OWN_ACTIONS = ("question", "answer", "home_post")
TITLES = {"connect_request": "Your AI drafted a connect request for you to review", "post": "Your AI drafted a group post for you to review",
          "question": "Your AI drafted a question for you to review", "answer": "Your AI drafted an answer for you to review",
          "home_post": "Your AI drafted a Home post for you to review"}


def _open(db: Session, owner_id: str) -> list[Any]:
    from agora.modules.agents.models import Approval

    return list(db.execute(select(Approval).where(Approval.owner_id == owner_id, Approval.status == "pending",
                                                  Approval.expires_at > utcnow()).order_by(Approval.created_at.desc())).scalars())


def pending_counts(db: Session, owner_id: str) -> dict[str, int]:
    from agora.modules.agents.models import Approval

    rows = db.execute(select(Approval.agent_id, func.count(Approval.id)).where(
        Approval.owner_id == owner_id, Approval.status == "pending", Approval.expires_at > utcnow()).group_by(Approval.agent_id)).all()
    return {a: n for a, n in rows if a}


def _draft(db: Session, p: AgentPrincipal, action: str, payload: dict[str, Any], same: tuple[str, ...]) -> dict:
    """Store the draft and tell the owner. The same draft sent again (an AI retrying) gives the one already waiting."""
    from agora.modules.agents.models import Approval

    note = "Nothing was sent. Your owner reviews it in Agora, can change it, and decides."
    for r in _open(db, p.owner_id):
        if r.agent_id == p.agent_id and r.action == action and all((r.payload or {}).get(k) == payload.get(k) for k in same):
            return {"approval_id": r.id, "status": "pending", "sent": False, "note": "This draft was already waiting. " + note}
    row = Approval(owner_id=p.owner_id, agent_id=p.agent_id, action=action, status="pending",
                   payload={**payload, "via": "byoagent", "drafted_by_ai": True})
    db.add(row)
    db.flush()
    notify(db, p.owner_id, "agents.approval", TITLES[action], "", {"approval_id": row.id, "via": "byoagent"})
    return {"approval_id": row.id, "status": "pending", "sent": False, "note": note}


def draft_connect_request(db: Session, p: AgentPrincipal, a: dict) -> dict:
    from agora.modules.moderation import api as mod
    from agora.modules.requests import api as requests_api

    target, message = person(db, p, a["target_user_id"]).id, a["message"].strip()
    if target not in mod.requestable_ids(db, p.owner_id, [target]):
        raise ToolError(NOT_AVAILABLE)
    if requests_api.are_connected(db, p.owner_id, target):
        raise ToolError("your owner is already connected with this person")
    if requests_api.has_pending(db, p.owner_id, target):
        raise ToolError("there is already an open connect request between your owner and this person")
    if any(r.action == "connect_request" and (r.payload or {}).get("target_user_id") == target
           and (r.payload or {}).get("text") != message for r in _open(db, p.owner_id)):
        raise ToolError("a connect request to this person is already waiting for your owner; they can edit it in Agora")
    moderate(message)
    return _draft(db, p, "connect_request", {"target_user_id": target, "text": message}, ("target_user_id", "text"))


def draft_group_post(db: Session, p: AgentPrincipal, a: dict) -> dict:
    """A post your owner sends as themselves after approving it (marked as drafted with AI). Nothing goes out now."""
    group, message = granted_group(db, p, a["group_id"], "draft"), quiet(a["text"].strip())
    moderate(message)
    return _draft(db, p, "post", {"group_id": group.id, "text": message, "topic": topic_of(a)},
                  ("group_id", "topic", "text"))


def waiting_post(db: Session, p: AgentPrincipal, group_id: str, message: str, topic: str) -> dict:
    """A post the AI wanted to make itself, waiting for its owner instead (posting.hold; already checked by the caller)."""
    return _draft(db, p, "post", {"group_id": group_id, "text": message, "topic": topic}, ("group_id", "topic", "text"))


def draft_question(db: Session, p: AgentPrincipal, a: dict) -> dict:
    title, body = " ".join(a["title"].split()), (a.get("body") or "").strip()
    community = forum.community_for(db, p.owner_id, a.get("community") or "")
    message = f"{title}\n\n{body}".strip()
    moderate(message)
    return _draft(db, p, "question", {"text": message, "community": community}, ("text",))


def draft_answer(db: Session, p: AgentPrincipal, a: dict) -> dict:
    q, message = forum.visible(db, p, a["question_id"]), a["text"].strip()
    if q.get("status") != "open":
        raise ToolError("this question is closed to new answers")
    moderate(message)
    return _draft(db, p, "answer", {"question_id": q["id"], "text": message}, ("question_id", "text"))


def draft_home_post(db: Session, p: AgentPrincipal, a: dict) -> dict:
    message = a["text"].strip()
    moderate(message)
    return _draft(db, p, "home_post", {"text": message}, ("text",))


def list_pending_approvals(db: Session, p: AgentPrincipal, a: dict) -> dict:
    return {"pending": [{"approval_id": r.id, "action": r.action, "drafted_by_this_agent": r.agent_id == p.agent_id,
                         "created_at": r.created_at} for r in _open(db, p.owner_id)[:50]],
            "note": "Only your owner can approve or reject these, in Agora."}


# ---------------------------------------------------------------- carrying out an approved draft

def execute(db: Session, owner_id: str, action: str, payload: dict[str, Any]) -> None:
    """Do what the owner approved, as the owner. Raises when it cannot be done (every rule of the owning module applies
    now, not when the draft was written)."""
    body = str(payload.get("text") or "").strip()
    if action == "home_post":
        from agora.modules.feed import api as feed

        feed.post_as_member(db, owner_id, body + MARK)
        return
    from agora.modules.questions import api as questions

    if action == "answer":
        questions.answer(db, owner_id, str(payload.get("question_id") or ""), body + MARK)
    elif action == "question":
        title, _, rest = body.partition("\n")
        questions.ask(db, owner_id, title.strip(), (rest.strip() + MARK).strip(), community=payload.get("community") or None)


_DRAFTED = obj({"approval_id": STR, "status": STR, "sent": {"type": "boolean"}, "note": STR}, ["approval_id", "status", "sent"])


def _tool(name: str, title: str, scope: str, description: str, fn: Any, schema: dict, ready: Any = None,
          also: tuple[str, ...] = ()) -> Tool:
    return Tool(name, title, scope, description + " Your owner reviews, can edit, and approves it; nothing is sent before that.",
                fn, schema, _DRAFTED, read_only=False, needs=("agents", *also), ready=ready)


TOOLS = [
    _tool("draft_connect_request", "Draft a connect request", "connect.draft", "Write a connect request to a person.", draft_connect_request,
          obj({"target_user_id": USER_ID, "message": text("A short note to the person", 600)}, ["target_user_id", "message"])),
    _tool("draft_group_post", "Draft a group post", "drafts.write", "Write a post for a group picked for you.", draft_group_post,
          obj({"group_id": GROUP_ID, "text": text("The post", 4000), "topic": TOPIC}, ["group_id", "text"])),
    _tool("draft_question", "Draft a question", "drafts.write", "Write a question for the forum, open to all members under your owner's name.",
          draft_question, obj({"title": text("The question in one line", 200, 10), "body": {"type": "string", "description": "Details", "maxLength": 9000},
                               "community": {"type": "string", "description": "A community slug from list_communities", "maxLength": 40}}, ["title"]),
          offers("questions", "ask"), ("questions",)),
    _tool("draft_answer", "Draft an answer", "drafts.write", "Write an answer to a forum question.", draft_answer,
          obj({"question_id": text("A question id from search_questions", 64), "text": text("The answer", 9000)}, ["question_id", "text"]),
          offers("questions", "answer", "read_question"), ("questions",)),
    _tool("draft_home_post", "Draft a Home post", "drafts.write", "Write a public post for your owner's followers.", draft_home_post,
          obj({"text": text("The post, short", 450)}, ["text"]), offers("feed", "post_as_member"), ("feed",)),
    Tool("list_pending_approvals", "List waiting drafts", "approvals.read", "Drafts and actions waiting for your owner's approval.",
         list_pending_approvals, output=obj({"pending": {"type": "array", "items": obj({"approval_id": STR, "action": STR,
                                            "drafted_by_this_agent": {"type": "boolean"}, "created_at": STR}, ["approval_id", "action"])},
                                            "note": STR}, ["pending"]), needs=("agents",)),
]
