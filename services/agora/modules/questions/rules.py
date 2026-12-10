"""Who may see and who may write what in Questions. The one place these rules live; every route goes through here.

Seeing a question or post by author A, as viewer V (all must hold; V always sees their own):
- A's account is active (banned, suspended, deleted or deactivated authors disappear for everyone else);
- no block either way, V has not muted A, and the text has none of V's muted words (only for V);
- the rule for younger members: a 13 to 17 author's content is shown only to viewers that rule allows
  (`moderation.api.teen_pair_allowed`), the same rule the feed and search use. Younger members may read adults'
  content (reading is not contact);
- the question's audience: `members` (any member), `connections` (A and A's connections), `group` (group members);
- a question posted in a community shows only while that community is approved (staff may suspend one).
Writing an answer or reply additionally needs `moderation.api.may_reach` with the question's author and with the
author of the post being replied to, since both are notified (contact). Voting is anonymous and needs only sight.

Everything fails closed: a moderation lookup error is a 500, never an allow.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User

from .models import Question, QuestionCommunity, QuestionPost

GONE = ("banned", "deleted", "deactivated", "suspended")


@dataclass
class Viewer:
    """Per-request cache of what a viewer's rules need (one lookup per author, not per row)."""

    db: Session
    user_id: str
    blocked: set[str] = field(default_factory=set)
    muted: set[str] = field(default_factory=set)
    words: list[str] = field(default_factory=list)
    _teen: dict[str, bool] = field(default_factory=dict)
    _active: dict[str, bool] = field(default_factory=dict)
    _connections: dict[str, set[str]] = field(default_factory=dict)
    _groups: set[str] | None = None
    _live: dict[str, bool] = field(default_factory=dict)
    community_names: dict[str, str] = field(default_factory=dict)
    admin_of: dict[str, bool] = field(default_factory=dict)
    flairs: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, db: Session, user_id: str) -> Viewer:
        from agora.modules.moderation import api as mod

        return cls(db=db, user_id=user_id, blocked=set(mod.blocked_ids(db, user_id)),
                   muted=set(mod.muted_ids(db, user_id)), words=list(mod.muted_words(db, user_id)))

    # ---------------------------------------------------------------- per-author facts
    def author_active(self, author_id: str | None) -> bool:
        if not author_id:
            return False
        if author_id not in self._active:
            u = self.db.get(User, author_id)
            self._active[author_id] = bool(u and u.status not in GONE)
        return self._active[author_id]

    def teen_ok(self, author_id: str) -> bool:
        if author_id == self.user_id:
            return True
        if author_id not in self._teen:
            from agora.modules.moderation import api as mod

            # Only a younger AUTHOR's content is limited; younger members may read adults' content.
            self._teen[author_id] = (not mod.is_minor(self.db, author_id)) or bool(
                mod.teen_pair_allowed(self.db, self.user_id, author_id))
        return self._teen[author_id]

    def connections(self, author_id: str) -> set[str]:
        if author_id not in self._connections:
            from agora.modules.requests import api as req

            self._connections[author_id] = set(req.connections_of(self.db, author_id))
        return self._connections[author_id]

    def in_group(self, group_id: str | None) -> bool:
        if not group_id:
            return False
        if self._groups is None:
            from agora.core import groups

            self._groups = {g.id for g in groups.groups_of(self.db, self.user_id)}
        return group_id in self._groups

    def community_live(self, slug: str | None) -> bool:
        """Questions in a community show only while staff keep it approved (suspended ones disappear)."""
        if not slug:
            return True
        if slug not in self._live:
            self._live[slug] = self.db.scalar(select(QuestionCommunity.status).where(
                QuestionCommunity.slug == slug)) == "approved"
        return self._live[slug]

    def is_admin(self, slug: str | None) -> bool:
        """The viewer is an owner or admin of this community (they see and can restore what its admins removed)."""
        if not slug:
            return False
        if slug not in self.admin_of:
            from .models import QuestionCommunityRole

            self.admin_of[slug] = self.db.scalar(select(QuestionCommunityRole.id).where(
                QuestionCommunityRole.slug == slug, QuestionCommunityRole.user_id == self.user_id)) is not None
        return self.admin_of[slug]

    def text_muted(self, *texts: str) -> bool:
        if not self.words:
            return False
        from agora.modules.moderation import api as mod

        return any(mod.text_is_muted(self.words, t) for t in texts if t)

    # ---------------------------------------------------------------- decisions
    def sees_person(self, author_id: str | None) -> bool:
        """Content by this author may be shown to the viewer (ignoring audience)."""
        if author_id == self.user_id:
            return True
        if not self.author_active(author_id):
            return False
        assert author_id is not None
        return author_id not in self.blocked and author_id not in self.muted and self.teen_ok(author_id)

    def in_audience(self, q: Question) -> bool:
        if q.author_id == self.user_id:
            return True
        if q.audience == "group":
            return self.in_group(q.group_id)
        if q.audience == "connections":
            return bool(q.author_id) and self.user_id in self.connections(q.author_id or "")
        return True

    def sees_question(self, q: Question, for_list: bool = False) -> bool:
        """The question page opens for the viewer. Lists also hide muted text. A deleted question with answers is a
        tombstone that only the people who answered in it can open (service.get_question decides that), a removed
        one only its author (with the reason)."""
        if q.status == "deleted" or q.author_id is None:
            return False
        if q.status == "removed":
            if for_list:
                return False
            if q.author_id != self.user_id and not (q.removed_by == "community" and self.is_admin(q.community)):
                return False
        if not self.sees_person(q.author_id) or not self.in_audience(q):
            return False
        if not self.community_live(q.community) and (for_list or q.author_id != self.user_id):
            return False
        return not (for_list and q.author_id != self.user_id and self.text_muted(q.title, q.body))

    def sees_post(self, p: QuestionPost, community: str | None = None) -> bool:
        """`community`: the question's community, so its admins still see what they removed (to restore it)."""
        if p.status == "removed" and p.removed_by == "community" and p.author_id != self.user_id \
                and self.is_admin(community):
            return self.sees_person(p.author_id)
        if p.status != "visible":
            return p.author_id == self.user_id and p.status == "removed"
        if p.author_id != self.user_id and self.text_muted(p.body):
            return False
        return self.sees_person(p.author_id)


def may_reach(db: Session, a: str, b: str | None) -> bool:
    if not b or a == b:
        return True
    from agora.modules.moderation import api as mod

    return bool(mod.may_reach(db, a, b))


def author_card(db: Session, viewer: Viewer, author_id: str | None, anonymous: bool) -> dict[str, Any] | None:
    """What the viewer sees of an author. Anonymous posts show no id or name to anyone but the author.
    Only fields the author lets this viewer see (profile.api.visible_profile)."""
    if author_id is None:
        return {"user_id": None, "display_name": "Former member", "anonymous": False, "mine": False}
    mine = author_id == viewer.user_id
    if anonymous and not mine:
        return {"user_id": None, "display_name": "Anonymous member", "anonymous": True, "mine": False}
    u = db.get(User, author_id)
    out: dict[str, Any] = {"user_id": author_id, "display_name": u.display_name if u else "", "anonymous": anonymous,
                           "mine": mine}
    from agora.modules.profile import api as prof

    p = prof.visible_profile(db, author_id, viewer.user_id)
    if p:
        out["display_name"] = p.get("display_name") or out["display_name"]
        for k in ("career_stage", "fields"):
            if k in p:
                out[k] = p[k]
    return out
