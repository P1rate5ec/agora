"""Who must approve a story: everyone whose work it cites, everyone it names, the paper's authors and whoever
drafted or edited it. A person who has since left the group still decides about words that name them."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import GroupMember, User


def reachable(db: Session, user_ids: set[str]) -> set[str]:
    from agora.modules.moderation import api as mod_api

    return set(mod_api.reachable_ids(db, user_ids)) if user_ids else set()


def manuscript_authors(db: Session, manuscript_id: str | None) -> set[str]:
    if not manuscript_id:
        return set()
    try:
        from agora.modules.publishing import api as pub

        return set(pub.manuscript_facts(db, manuscript_id).get("author_ids", []))
    except Exception:  # noqa: BLE001 - module off: the authors already in the story stay
        return set()


def named_in(db: Session, group_id: str, text: str) -> set[str]:
    """Present and former group members named in `text`, by full name or by first name (better one approval too
    many than a person quoted without being asked)."""
    rows = db.execute(select(User.id, User.display_name).join(GroupMember, GroupMember.user_id == User.id)
                      .where(GroupMember.group_id == group_id, User.is_agent.is_(False))).all()
    low = text.casefold()
    out = set()
    for uid, name in rows:
        words = (name or "").casefold().split()
        if not words:
            continue
        for needle in {" ".join(words), words[0]}:
            if len(needle) >= 3 and re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", low):
                out.add(uid)
    return out


def approvers(db: Session, group_id: str, manuscript_id: str | None, title: str, claims: list[dict[str, Any]],
              items: list[dict[str, Any]], actors: set[str], every_item: bool) -> list[str]:
    """`every_item`: a fresh draft asks everyone in the timeline; after editing, those cited or named."""
    cited = {r for c in claims for r in c["refs"]}
    owners = {i["owner_id"] for i in items if i["owner_id"] and (every_item or i["id"] in cited)}
    named = named_in(db, group_id, " ".join([title, *(c["text"] for c in claims)]))
    ids = {u for u in owners | named | actors | manuscript_authors(db, manuscript_id) if u}
    return sorted(reachable(db, ids))
