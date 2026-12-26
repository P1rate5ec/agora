"""Tools for the question forum, communities and app search.

What an AI gets from the forum: questions open to all members that its owner may see. Text comes along only when its
author signed it and turned AI on in their own settings; everything else is a link the owner can open. Search covers
what any member may find (public groups, public posts, papers), never the owner's private groups or messages."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .oauth_urls import link
from .people import OPT_STR, ai_opted_in
from .service import AgentPrincipal
from .toolspec import INT, STR, Tool, ToolError, listing, number, obj, offers, text
from .untrusted import mark, plain, result, untrusted

NOT_FOUND = "question not found, or not open to all members"
SEARCH_KINDS = ("groups", "posts", "papers")
MAX_ANSWERS = 20


def visible(db: Session, p: AgentPrincipal, question_id: str) -> dict[str, Any]:
    """The question as its owner sees it, only when it is open to all members."""
    from agora.modules.questions import api as questions

    try:
        q = questions.read_question(db, p.owner_id, question_id)
    except HTTPException as exc:
        raise ToolError(NOT_FOUND) from exc
    if not q or q.get("audience") != "members" or q.get("status") not in ("open", "closed"):
        raise ToolError(NOT_FOUND)
    return q


def _shared(db: Session, p: AgentPrincipal, item: dict[str, Any]) -> bool:
    """May the AI read this text? Signed by the owner, or by a member who turned AI on. Unsigned text never: whether
    it is shown must not say anything about who wrote it."""
    if item.get("anonymous", True):
        return False
    return item.get("author_id") == p.owner_id or ai_opted_in(db, item.get("author_id"))


def _question(db: Session, p: AgentPrincipal, q: dict[str, Any]) -> dict[str, Any]:
    shared = _shared(db, p, q)
    return {"id": q["id"], "title": untrusted("question", q.get("title"), 200) if shared else None, "shared_with_ai": shared,
            "status": q["status"], "answer_count": int(q.get("answer_count") or 0), "answered": bool(q.get("answered")),
            "url": link(f"/questions/{q['id']}")}


def search_questions(db: Session, p: AgentPrincipal, a: dict) -> dict:
    from agora.modules.questions import api as questions

    out = []
    for hit in questions.search_questions(db, p.owner_id, a["query"].strip(), a.get("limit", 10)):
        try:
            out.append(_question(db, p, visible(db, p, hit["id"])))
        except ToolError:
            continue
    return result({"questions": out, "note": "A question without a title is one whose author has not shared it with AI; your owner can open its link."})


def read_question(db: Session, p: AgentPrincipal, a: dict) -> dict:
    q = visible(db, p, a["question_id"])
    head = _question(db, p, q)
    answers = [x for x in q.get("answers") or [] if _shared(db, p, x)]
    return result({**head, "body": untrusted("question", q.get("body")) if head["shared_with_ai"] else None,
                   "answers": [{"id": x["id"], "text": untrusted("answer", x.get("body")), "accepted": bool(x.get("accepted")),
                                "score": int(x.get("score") or 0)} for x in answers[:MAX_ANSWERS]],
                   "answers_not_shared": len(q.get("answers") or []) - len(answers)})


def _communities(db: Session, owner_id: str) -> list[dict[str, Any]]:
    from agora.modules.questions import api as questions

    fn = getattr(questions, "list_communities", None)
    return fn(db, owner_id) if fn else [{**c, "joined": True} for c in questions.communities_of(db, owner_id)]


def community_for(db: Session, owner_id: str, slug: str) -> str | None:
    """A community the owner may ask in, or None when the draft names none."""
    slug = slug.strip().lower().removeprefix("a/")
    if slug and slug not in {c["slug"] for c in _communities(db, owner_id)}:
        raise ToolError("community not found; use a slug from list_communities, or leave it out")
    return slug or None


def list_communities(db: Session, p: AgentPrincipal, a: dict) -> dict:
    return result({"communities": [
        {"slug": c["slug"], "name": untrusted("community", c.get("name"), 200), "joined": bool(c.get("joined")),
         "description": untrusted("community", c.get("description"), 500) if c.get("description") else None,
         "url": link(f"/questions/communities/{c['slug']}")} for c in _communities(db, p.owner_id)[:200]]})


def _url(url: str | None) -> str | None:
    return None if not url else link(plain(url, 500)) if url.startswith("/") else plain(url, 500) if url.startswith("https://") else None


def search_agora(db: Session, p: AgentPrincipal, a: dict) -> dict:
    """Only what BOTH the owner and a member with no groups or connections (the agent's own identity) would find: the
    first keeps out people the owner blocked, the second anything private to the owner."""
    from agora.modules.search import api as search

    kinds = [a["kind"]] if a.get("kind") else list(SEARCH_KINDS)
    limit = a.get("limit", 10)
    out: list[dict[str, Any]] = []
    for kind in kinds:
        anyone = {r["id"] for r in search.search(db, p.user_id, a["query"], kind, 50)["results"]}
        rows = [r for r in search.search(db, p.owner_id, a["query"], kind, 50)["results"] if r["id"] in anyone]
        out += [{"type": kind, "id": plain(r["id"], 300), "title": mark(kind, r.get("title") or ""), "snippet": mark(kind, r.get("snippet") or ""),
                 "url": _url(r.get("url"))} for r in rows[:limit]]
    return result({"results": out})


_Q = {"id": STR, "title": OPT_STR, "shared_with_ai": {"type": "boolean"}, "status": STR, "answer_count": INT,
      "answered": {"type": "boolean"}, "url": STR}
_ANSWER = obj({"id": STR, "text": STR, "accepted": {"type": "boolean"}, "score": INT}, ["id", "text"])
_HIT = obj({"type": STR, "id": STR, "title": STR, "snippet": STR, "url": OPT_STR}, ["type", "id", "title"])
QUERY = {**text("What to look for, in plain words", 200), "minLength": 3}
TOOLS = [
    Tool("search_agora", "Search Agora", "search.read", "Search public groups, public posts and papers. Use search_people for people "
         "and search_questions for the question forum.", search_agora,
         obj({"query": QUERY, "kind": {"type": "string", "enum": list(SEARCH_KINDS), "description": "Only this kind (default: all)"},
              "limit": number("How many of each kind", 1, 20)}, ["query"]), listing("results", _HIT), needs=("search",)),
    Tool("search_questions", "Search the question forum", "questions.read", "Search questions open to all members.", search_questions,
         obj({"query": QUERY, "limit": number("How many questions", 1, 10)}, ["query"]),
         listing("questions", obj(_Q, ["id", "url", "shared_with_ai"]), note=STR), needs=("questions",), ready=offers("questions", "read_question")),
    Tool("read_question", "Read a question", "questions.read", "One question and its answers, from authors who share with AI.", read_question,
         obj({"question_id": text("A question id from search_questions", 64)}, ["question_id"]),
         listing("answers", _ANSWER, **_Q, body=OPT_STR, answers_not_shared=INT), needs=("questions",), ready=offers("questions", "read_question")),
    Tool("list_communities", "List communities", "questions.read", "Communities of the question forum your owner can ask in.",
         list_communities, output=listing("communities", obj({"slug": STR, "name": STR, "description": OPT_STR, "joined": {"type": "boolean"},
                                                              "url": STR}, ["slug", "name"])),
         needs=("questions",)),
]
