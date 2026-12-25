"""Group assistant: a shared AI member of a group, governed by the group's ai_policy."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core import sideeffects
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, User

from . import background, consent, failures, identity
from . import runtime as rt
from . import skills as installed_skills
from .delivery import deliver
from .models import Agent, AgentMemory
from .prompting import chat_lines, safe_output

log = logging.getLogger("agora.agents")
AGENT_CHAIN_CAP = 3  # consecutive replies triggered by other agents in one topic before the assistant goes quiet
STALE_AFTER = timedelta(minutes=15)  # a mention that could not be handled for this long is not answered any more
# "@assistant" or "@ai" standing on its own: not inside an address (bob@ai.org), a path, or a longer name (@ai-team).
MENTION_RE = re.compile(r"(?<![\w.@/+\-`])@(?:\*{2}(?:assistant|ai)\*{2}|(?:assistant|ai)(?![\w@]|[.\-/]\w))", re.IGNORECASE)
_NOT_SAID = re.compile(r"(```|~~~).*?(?:\1|\Z)|`[^`\n]*`|^[ \t]*>[^\n]*", re.DOTALL | re.MULTILINE)  # code and quotes of others
COMMANDS = [{"command": "summarize", "label": "Sum up this topic"}, {"command": "papers", "label": "Find papers about something"},
            {"command": "quiz", "label": "Make a short quiz"}, {"command": "schedule", "label": "Plan a reading schedule"},
            {"command": "", "label": "Ask anything else in your own words"}]


def mentions_assistant(text: str) -> bool:
    """Did the writer call the assistant themselves (not in a quote or in code)?"""
    return MENTION_RE.search(_NOT_SAID.sub(" ", text or "")) is not None


def get_assistant(db: Session, group_id: str) -> Agent | None:
    return db.execute(select(Agent).where(Agent.group_id == group_id, Agent.kind == "group_assistant")
                      .order_by(Agent.created_at).limit(1)).scalar_one_or_none()


def _groups_api():
    try:
        from agora.modules.groups import api
    except ImportError as exc:  # fail closed: nothing joins a group without its own checks
        raise Forbidden("the group assistant is unavailable right now") from exc
    return api


def set_assistant(db: Session, group_id: str, actor_id: str, enabled: bool) -> dict:
    group = core_groups.get_group(db, group_id)
    core_groups.require_group_admin(db, group_id, actor_id)
    gapi = _groups_api()
    gapi.lock_group(db, group_id)  # two admins switching at once make one assistant
    agent = get_assistant(db, group_id)
    if enabled:
        if group.ai_policy == "humans_only":
            raise Forbidden("this group is humans-only; AI agents cannot be installed")
        if group.status != "open":
            raise Conflict("this group is archived")
        if agent is None:
            agent = rt.create_agent(db, "group_assistant", "Group Assistant", owner_user_id=None, group_id=group_id)
        elif not agent.bot_email:
            _try_account(db, agent)
        agent.enabled = True
        db.flush()
        consent.ai_since(db, group)  # opens the reading window now if it was never recorded
        if not core_groups.is_member(db, group_id, agent.user_id):
            gapi.admit(db, group_id, agent.user_id, via="system", by_user_id=actor_id)
    elif agent is not None:
        agent.enabled = False
        core_groups.remove_member(db, group_id, agent.user_id)
    rt.audit(db, agent, "assistant.enabled" if enabled else "assistant.disabled", actor_id=actor_id, group_id=group_id)
    return state(db, group_id, actor_id)


def _try_account(db: Session, agent: Agent) -> None:
    try:
        identity.make_chat_account(db, agent)
    except Exception as exc:  # noqa: BLE001 - the queued retry (identity.ACCOUNT) goes on
        log.warning("chat account for the assistant could not be made yet (%s)", type(exc).__name__)


def state(db: Session, group_id: str, viewer_id: str) -> dict:
    """Everything a member needs to know about the assistant of one group, in plain words."""
    from . import usage

    group = core_groups.get_group(db, group_id)
    me = core_groups.require_member(db, group_id, viewer_id)
    agent = get_assistant(db, group_id)
    enabled = bool(agent and agent.enabled)
    reason = None
    if group.status != "open":
        reason = "This group is archived."
    elif group.ai_policy == "humans_only":
        reason = "This group is humans-only. A group admin can allow AI in the group's settings."
    elif not enabled:
        reason = "The assistant is off. A group admin can turn it on."
    elif agent is not None and not core_groups.is_member(db, group_id, agent.user_id):
        reason = "The assistant was removed from this group. A group admin can turn it on again."
    since = consent.ai_since(db, group) if group.ai_policy != "humans_only" else None
    replies = {"post": "topic", "read": "private"}.get(group.ai_policy, "none")
    notes = {"topic": "Replies appear in the topic, labelled as AI.", "private": "Replies come to you privately.", "none": ""}
    return {"group_id": group_id, "enabled": enabled, "working": enabled and reason is None, "reason": reason,
            "ai_policy": group.ai_policy, "can_manage": me.role == "admin", "agent_user_id": agent.user_id if agent else None,
            "agent_name": agent.name if agent else None, "ai_since": since.isoformat() if since else None,
            "my_ai_opt_in": rt.has_opted_in(db, viewer_id),
            "reads_note": "It reads only messages from members who turned AI on, written after this group allowed AI. "
                          "What you ask it is sent to the AI.",
            "replies": replies, "replies_note": notes[replies], "commands": COMMANDS if enabled else [],
            "skills": [{"name": s["name"], "version": s["version"]} for s in installed_skills.installed(db, "group", group_id)],
            "usage": usage.plain(db, "group", group_id) if me.role == "admin" else None}


def _active_assistant(db: Session, group: Group) -> Agent:
    agent = get_assistant(db, group.id)
    if agent is None or not agent.enabled or not core_groups.is_member(db, group.id, agent.user_id):
        raise NotFound("the group assistant is not enabled for this group")
    if group.ai_policy == "humans_only":
        raise Forbidden("this group is humans-only")
    if group.status != "open":
        raise Forbidden("this group is archived")
    return agent


def _chat_block(db: Session, group: Group, topic: str | None) -> list[tuple[str, str]]:
    # Audit N9: only messages written after the group allowed AI, from senders who agreed (consent.py).
    msgs = consent.read_chat(db, group, topic)
    if not msgs:
        return []
    rows = [(str(m.get("sender_name") or "member"), str(m.get("content") or "")) for m in msgs]
    return [(f"group chat{' topic ' + topic if topic else ''}", chat_lines(rows))]


def _llm(db: Session, agent: Agent, group: Group, purpose: str, task: str, blocks: list[tuple[str, str]],
         actor_id: str | None, topic: str | None = None, asked: str = "", private: bool = True) -> str:
    # Audit N9: memory is per asker, so one member's private question never reaches another member's answer; and what a
    # member asked in private is not remembered when the answer is posted in front of the group.
    scope = rt.memory_scope(group.id, topic, actor_id, private)
    tier = rt.tier_for(db, actor_id, f"assistant.{purpose}", "fast" if purpose == "summarize" else "standard")
    messages = rt.build_messages(task, blocks, rt.peek_memory(db, agent.id, scope), installed_skills.for_agent(db, agent))
    text = rt.call_llm(db, purpose=f"assistant.{purpose}", system=rt.system_prompt("You are the shared assistant of a study group."),
                       messages=messages, tier=tier, group_id=group.id, agent=agent, actor_id=actor_id, max_tokens=1200,
                       asker_group=True)
    text = safe_output(text, messages[0]["content"])
    mem = rt.get_memory(db, agent.id, scope)
    if asked:
        rt.remember(db, mem, "user", asked[:500])
    rt.remember(db, mem, "assistant", f"[{purpose}] {text[:500]}")
    return text


def summarize(db: Session, group_id: str, topic: str | None = None, actor_id: str | None = None, private: bool = True) -> str:
    group = core_groups.get_group(db, group_id)
    agent = _active_assistant(db, group)
    blocks = _chat_block(db, group, topic)
    if not blocks:
        return ("There is nothing I can summarize yet. I only read messages from members who turned AI on, written after "
                "this group allowed AI.")
    return _llm(db, agent, group, "summarize", "Summarize the discussion above: key points, decisions, open questions, "
                "and list any papers mentioned.", blocks, actor_id, topic, private=private)


def answer(db: Session, group_id: str, question: str, asker_id: str, topic: str | None = None, private: bool = True) -> str:
    group = core_groups.get_group(db, group_id)
    agent = _active_assistant(db, group)
    blocks = [*_chat_block(db, group, topic), ("question from a member", question)]
    return _llm(db, agent, group, "answer", "Answer the member's question, using the group chat as context if relevant.",
                blocks, asker_id, topic, asked=question, private=private)


def _search_works(query: str) -> list[dict]:
    """DOI/arXiv id -> that paper; otherwise recent arXiv matches. [] when integrations is missing or down."""
    try:
        from agora.modules.integrations import api as integrations_api

        if integrations_api.parse_identifier(query):
            paper = integrations_api.resolve_paper(query)
            return [paper] if paper else []
        return list(integrations_api.new_arxiv_papers(query))[:5]
    except Exception as exc:  # noqa: BLE001 - missing or down: the caller falls back to marked suggestions
        log.info("paper search is not available (%s)", type(exc).__name__)
        return []


def find_papers(db: Session, group_id: str, query: str, asker_id: str, private: bool = True) -> str:
    group = core_groups.get_group(db, group_id)
    agent = _active_assistant(db, group)
    works = _search_works(query)
    if works:
        lines = [f"- {w.get('title', '?')} ({w.get('year') or 'n.d.'}){' doi:' + w['doi'] if w.get('doi') else ''}" for w in works]
        rt.audit(db, agent, "assistant.find_papers", actor_id=asker_id, group_id=group_id, detail={"results": len(works)})
        return safe_output("Papers found:\n" + "\n".join(lines))
    text = _llm(db, agent, group, "papers", "Suggest up to 5 well-known papers relevant to the request. Mark them clearly as "
                "unverified suggestions that members should check.", [("paper request from a member", query)], asker_id,
                asked=query, private=private)
    return "These suggestions are from the AI's memory and may be wrong. Check that each paper exists.\n\n" + text


def quiz(db: Session, group_id: str, topic: str | None, asker_id: str, private: bool = True) -> str:
    group = core_groups.get_group(db, group_id)
    agent = _active_assistant(db, group)
    blocks = _chat_block(db, group, topic) or [("quiz topic", topic or group.name)]
    return _llm(db, agent, group, "quiz", "Write a short 3-question quiz (with answers at the end) on the material above.",
                blocks, asker_id, topic, private=private)


def reading_schedule(db: Session, group_id: str, request: str, asker_id: str, private: bool = True) -> str:
    group = core_groups.get_group(db, group_id)
    agent = _active_assistant(db, group)
    blocks = [*_chat_block(db, group, None), ("schedule request from a member", request)]
    return _llm(db, agent, group, "schedule", "Propose a weekly reading schedule for the group based on the request.",
                blocks, asker_id, asked=request, private=private)


def run_command(db: Session, group_id: str, text: str, asker_id: str, topic: str | None, private: bool = True) -> str:
    body = MENTION_RE.sub("", text).strip()
    low = body.lower()
    if re.match(r"(summari[sz]e|summary|tl;?dr)\b", low):
        return summarize(db, group_id, topic, asker_id, private)
    if re.match(r"(papers\b|find\s+papers?\b)", low):
        query = re.sub(r"^(find\s+)?papers?\s*(on|about)?\s*", "", body, flags=re.IGNORECASE).strip()
        return find_papers(db, group_id, query or topic or core_groups.get_group(db, group_id).name, asker_id, private)
    if re.match(r"quiz\b", low):
        return quiz(db, group_id, topic, asker_id, private)
    if re.match(r"(reading\s+)?schedule\b", low):
        return reading_schedule(db, group_id, body, asker_id, private)
    if not body:
        raise BadRequest("Ask me something after my name, for example: summarize, papers on a subject, quiz, or a question.")
    return answer(db, group_id, body, asker_id, topic, private)


def ask(db: Session, group_id: str, asker_id: str, text: str, topic: str | None, post: bool) -> dict:
    """A member's request from the group page. `post` shares the answer the way the group allows (deliver)."""
    core_groups.require_member(db, group_id, asker_id)
    group = core_groups.get_group(db, group_id)
    private = not (post and group.ai_policy == "post")
    reply = run_command(db, group_id, text, asker_id, topic, private)
    agent = get_assistant(db, group_id)
    delivered = deliver(db, group, agent, asker_id, topic, reply) if post and agent is not None else "response"
    return {"answer": reply, "label": rt.AI_LABEL, "delivered": delivered}


def _strip_engine_mention(text: str, name: str) -> str:
    """Remove a chat-engine mention of the assistant ("@Group Assistant (AI)" or "@**Group Assistant (AI)|12**")."""
    pat = r"@_?\*{0,2}" + re.escape(name) + r"(?:\|\d+)?\*{0,2}"
    return re.sub(pat, "", text, flags=re.IGNORECASE).strip()


def _chain_allows(db: Session, agent: Agent, group_id: str, topic: str | None, from_agent: bool) -> bool:
    """The loop guard, counted with one conditional UPDATE so two messages at once cannot both take the last turn."""
    mem = rt.get_memory(db, agent.id, rt.memory_scope(group_id, topic, "chain", False))
    if not from_agent:
        mem.agent_chain = 0
        db.flush()
        return True
    res = db.execute(update(AgentMemory).where(AgentMemory.id == mem.id, AgentMemory.agent_chain < AGENT_CHAIN_CAP)
                     .values(agent_chain=AgentMemory.agent_chain + 1).execution_options(synchronize_session=False))
    db.refresh(mem)
    return res.rowcount == 1


def on_chat_message(db: Session, payload: dict) -> None:
    """`chat.message` (bridge schema: user_id, group_id, text, topic, mentioned_user_ids). Triggered by "@assistant",
    "@ai", or a chat-engine mention of the assistant's own chat account. The answer is written after this transaction
    (background.start): the chat engine's delivery never waits for the model."""
    group_id, text, sender = payload.get("group_id"), payload.get("text") or "", payload.get("user_id")
    if not group_id or not sender:
        return
    group = db.get(Group, group_id)
    agent = get_assistant(db, group_id) if group else None
    if group is None or agent is None or not agent.enabled or group.ai_policy == "humans_only" or group.status != "open":
        return
    if agent.user_id in (payload.get("mentioned_user_ids") or []):
        bot = rt.agent_user(db, agent)
        text = _strip_engine_mention(text, bot.display_name if bot else agent.name)
    elif not mentions_assistant(text):
        return
    if sender == agent.user_id or not all(core_groups.is_member(db, group_id, u) for u in (sender, agent.user_id)):
        return
    topic = payload.get("topic")
    sender_user = db.get(User, sender)
    if not _chain_allows(db, agent, group_id, topic, bool(sender_user and sender_user.is_agent)):
        rt.audit(db, agent, "assistant.loop_guard", group_id=group_id)
        return
    background.start(db, background.REPLY, {"group_id": group_id, "user_id": sender, "topic": topic, "text": text[:4000],
                                            "at": utcnow().isoformat()})


@sideeffects.handler(background.REPLY, isolated=True, scrub=True)  # the payload carries the member's question
def _reply(db: Session, payload: dict) -> None:
    background.begin(db)
    if utcnow() - datetime.fromisoformat(payload["at"]) > STALE_AFTER:
        return
    group_id, sender, topic = payload["group_id"], payload["user_id"], payload.get("topic")
    group = db.get(Group, group_id)
    agent = get_assistant(db, group_id) if group else None
    if group is None or agent is None or not agent.enabled or not core_groups.is_member(db, group_id, sender):
        return
    try:
        reply = run_command(db, group_id, payload["text"], sender, topic, private=group.ai_policy != "post")
    except HTTPException as exc:
        reply = f"I can't help right now. {failures.plain(exc)}"
    except Exception as exc:  # noqa: BLE001 - never silence: the member gets an answer, the log gets the type
        log.error("the group assistant failed (%s)", type(exc).__name__)
        if background.owns_transaction(db):
            db.rollback()
        reply = failures.GENERIC_CHAT
    deliver(db, group, agent, sender, topic, reply)
