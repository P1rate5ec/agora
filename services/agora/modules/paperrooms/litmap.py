"""A group's literature map: the papers it reads (its paper room, its journal clubs) and which cites which."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import NotFound

from .models import ClubPaper, ClubVote, PaperRoom

MAX_PAPERS = 200
MAX_PEOPLE = 200  # whose own works are looked at


def _norm(ref: str) -> str:
    r = ref.lower().strip()
    r = re.sub(r"^https?://(dx\.)?doi\.org/", "", r)
    r = re.sub(r"^https?://arxiv\.org/abs/", "arxiv:", r)
    return re.sub(r"^doi:", "", r)


def _node_ids(doi: str | None, arxiv: str | None, openalex: str | None) -> set[str]:
    raw = [doi, f"arxiv:{arxiv}" if arxiv else None, openalex]
    return {_norm(x) for x in raw if x}


def _wrote(db: Session, people: list[str]) -> dict[str, set[str]]:
    """Each person's own DOIs, from imports verified against their ORCID sign-in only: a claimed identity never puts
    somebody's name on a paper."""
    try:
        from agora.modules.integrations.api import works_for

        return {uid: {_norm(w["doi"]) for w in works_for(db, uid) or [] if w.get("doi") and w.get("unverified") is False}
                for uid in people[:MAX_PEOPLE]}
    except Exception:  # noqa: BLE001
        return {}


def literature_map(db: Session, group_id: str, viewer_id: str) -> dict[str, Any]:
    from agora.modules.profile import api as profile

    if not groups.is_member(db, group_id, viewer_id):
        raise NotFound("group not found")
    members = groups.member_ids(db, group_id, humans_only=True)
    papers: dict[str, dict[str, Any]] = {}
    for r in db.execute(select(PaperRoom).where(PaperRoom.group_id == group_id).limit(MAX_PAPERS)).scalars():
        papers[r.key] = {"title": r.title, "url": r.url, "year": r.year, "ids": _node_ids(r.doi, r.arxiv_id, r.openalex_id),
                         "refs": r.references or [], "readers": set(members), "proposers": {r.created_by}}
    rows = list(db.execute(select(ClubPaper).where(ClubPaper.group_id == group_id).order_by(ClubPaper.created_at.desc())
                           .limit(MAX_PAPERS)).scalars())
    votes: dict[str, set[str]] = {p.id: set() for p in rows}
    if rows:
        for pid, uid in db.execute(select(ClubVote.paper_id, ClubVote.user_id).where(ClubVote.paper_id.in_(list(votes)))):
            votes[pid].add(uid)
    for p in rows:
        m = p.meta or {}
        node = papers.setdefault(p.key, {
            "title": p.title, "url": p.url, "year": m.get("year"), "refs": m.get("references") or [], "readers": set(),
            "ids": _node_ids(m.get("doi"), m.get("arxiv_id"), m.get("openalex_id")), "proposers": set()})
        node["proposers"].add(p.proposed_by)
        node["readers"] |= {p.proposed_by} | votes[p.id]
    here = set(members)
    works = _wrote(db, members) if papers else {}
    nodes, edges = [], []
    for key, n in papers.items():
        wrote = {u for u, dois in works.items() if dois & n["ids"]}
        nodes.append({"id": key, "title": n["title"], "url": n["url"], "year": n["year"], "wrote": sorted(wrote),
                      "read": sorted((n["readers"] & here) - wrote), "proposed_by": sorted(n["proposers"] & here)})
    owner = {i: key for key, n in papers.items() for i in n["ids"]}
    for key, n in papers.items():
        cited = {owner[r] for r in (_norm(x) for x in n["refs"]) if r in owner} - {key}
        edges += [{"from": key, "to": other, "kind": "cites"} for other in sorted(cited)]
    names = profile.visible_names(db, members, viewer_id)
    return {"group_id": group_id, "nodes": nodes, "edges": edges, "me": viewer_id,
            "members": names | ({viewer_id: "You"} if viewer_id in here else {})}
