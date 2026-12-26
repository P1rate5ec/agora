"""Who may see and who may write what in Questions. The one place these rules live; every route goes through here.

Seeing a question or post by author A, as viewer V (all must hold; V always sees their own):
- A's account is active (banned, suspended, deleted or deactivated authors disappear for everyone else; a
  deactivated author's ANONYMOUS content stays, review L10);
- for NAMED content: no block either way and V has not muted A. For ANONYMOUS content V's blocks and mutes are never
  consulted (audit P2-2: otherwise muting a suspect and reloading tells V who wrote it). Instead, a post written to
  reach someone who blocked its writer or was blocked by them (or whom the teen rule keeps apart) is "shadowed" for
  that person when it is written (`QuestionPost.shadow_for`): fixed at write time, so later blocks change nothing observable;
- the text has none of V's muted words (only for V; text-based, so it says nothing about the author);
- the rule for younger members: a 13 to 17 author's NAMED content is shown only to viewers that rule allows
  (`moderation.api.teen_pair_allowed`), the same rule the feed and search use. Their ANONYMOUS content is decided by
  age class only: never shown to adults, shown to other younger members (review 2 finding 1: teen_pair_allowed rests on
  a connection or shared group the viewer can drop, and dropping one and reloading named the anonymous author).
  Younger members may read adults' content (reading is not contact);
- the question's audience: `members` (any member), `connections` (A and A's connections), `group` (group members);
- a question posted in a community shows only while that community is approved (staff may suspend one).
Writing an answer or reply additionally needs `moderation.api.may_reach` with the question's author and with the
author of the post being replied to, since both are notified (contact). When that author is NAMED, a failure refuses
(403). When that author is ANONYMOUS, refusing would tell the writer something about who it is (audit P2-10), so the
post is accepted the same way and shadowed for that author instead: they never see it and are never notified. Every
counter and timestamp is global (review C1: a counter that skipped shadowed posts was an oracle); only the shadowed
person's own rendering subtracts what they cannot see (shadow.py). Voting is anonymous and needs only sight.

Everything fails closed: a moderation lookup error is a 500, never an allow.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Forbidden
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
    _minor: dict[str, bool] = field(default_factory=dict)
    _connections: dict[str, set[str]] = field(default_factory=dict)
    _groups: set[str] | None = None
    _live: dict[str, bool] = field(default_factory=dict)
    community_names: dict[str, str] = field(default_factory=dict)
    admin_of: dict[str, bool] = field(default_factory=dict)
    flairs: dict[str, Any] = field(default_factory=dict)
    shadow_index: dict[str, list[QuestionPost]] | None = None  # shadow.py: this viewer's shadowed posts by question
    _status: dict[str, str] = field(default_factory=dict)
    cards: dict[str, dict[str, Any]] = field(default_factory=dict)  # prefetched author cards (profile.api.visible_cards)
    _my_connections: set[str] | None = None
    _reach: dict[str, bool] = field(default_factory=dict)  # may_reach(viewer, author)

    @classmethod
    def load(cls, db: Session, user_id: str) -> Viewer:
        from agora.modules.moderation import api as mod

        return cls(db=db, user_id=user_id, blocked=set(mod.blocked_ids(db, user_id)),
                   muted=set(mod.muted_ids(db, user_id)), words=list(mod.muted_words(db, user_id)))

    # ---------------------------------------------------------------- batch prefetch (lists: no query per row)
    def prefetch(self, author_ids: Any, cards: bool = False) -> None:
        """Load the per-author facts for many authors at once: account status, reachability and age class (and, with
        `cards`, the author cards and rank flair the list shows). Later per-author calls read these caches."""
        ids = {a for a in author_ids if a and a != self.user_id}
        new = {a for a in ids if a not in self._status}
        if new:
            from agora.modules.moderation import api as mod

            found = dict(self.db.execute(select(User.id, User.status).where(User.id.in_(new))).all())
            live = set(mod.reachable_ids(self.db, new)) if hasattr(mod, "reachable_ids") else None
            minors = set(mod.minor_ids(self.db, new | ({self.user_id} - set(self._minor)))) \
                if hasattr(mod, "minor_ids") else None
            for a in new:
                self._status[a] = found.get(a, "deleted")
                if live is not None:
                    self._status[f"reach:{a}"] = "yes" if a in live else "no"
                if minors is not None:
                    self._minor[a] = a in minors
            if minors is not None and self.user_id not in self._minor:
                self._minor[self.user_id] = self.user_id in minors
        if not cards:
            return
        need = {a for a in ids | {self.user_id} if a not in self.cards}
        if need:
            from agora.modules.profile import api as prof

            fn = getattr(prof, "visible_cards", None)
            if fn is not None:
                got = fn(self.db, need, self.user_id, ("career_stage", "fields"))
                for a in need:
                    self.cards[a] = got.get(a) or {}
        want = [a for a in ids | {self.user_id} if a not in self.flairs]
        if want:
            try:
                from agora.modules.reputation import api as rep

                self.flairs.update(rep.flair_for(self.db, want, self.user_id))  # type: ignore[attr-defined]
            except (ImportError, AttributeError):
                self.flairs.update(dict.fromkeys(want))

    def prefetch_reach(self, author_ids: Iterable[str]) -> None:
        """`may_reach` with many authors at once (a thread's reply buttons)."""
        new = {a for a in author_ids if a and a not in self._reach}
        if new:
            from agora.modules.moderation import api as mod

            ok = mod.may_reach_ids(self.db, self.user_id, new)
            self._reach.update({a: a in ok for a in new})

    def may_reach(self, author_id: str | None) -> bool:
        if author_id not in self._reach:
            return may_reach(self.db, self.user_id, author_id)
        return self._reach[author_id]

    # ---------------------------------------------------------------- per-author facts
    def author_active(self, author_id: str | None, anonymous: bool = False) -> bool:
        """Review L10: an ANONYMOUS item stays up when its author deactivates (a deactivation that made anonymous
        posts vanish at the same moment would link them to the account); the same for an age hold. Banned, suspended
        and deleted authors' content goes for everyone else, anonymous or not; named content also goes while the
        author may not be reached (moderation.api.is_reachable: deactivated, held, never checked)."""
        if not author_id:
            return False
        if author_id not in self._status:
            u = self.db.get(User, author_id)
            self._status[author_id] = u.status if u else "deleted"
        status = self._status[author_id]
        if anonymous:  # an age hold or a reset age check must not unmask anonymous posts either
            return status not in GONE or status == "deactivated"
        return status not in GONE and self._reachable(author_id)

    def _reachable(self, author_id: str) -> bool:
        """moderation.api.is_reachable: named content of an age-held or never-checked account is shown to no one."""
        key = f"reach:{author_id}"
        if key not in self._status:
            from agora.modules.moderation import api as mod

            fn = getattr(mod, "is_reachable", None)
            self._status[key] = "yes" if fn is None or fn(self.db, author_id) else "no"
        return self._status[key] == "yes"

    def _is_minor(self, user_id: str) -> bool:
        if user_id not in self._minor:
            from agora.modules.moderation import api as mod

            self._minor[user_id] = bool(mod.is_minor(self.db, user_id))
        return self._minor[user_id]

    def teen_ok(self, author_id: str, anonymous: bool = False) -> bool:
        """Only a younger AUTHOR's content is limited; younger members may read adults' content.
        NAMED content: `moderation.api.teen_pair_allowed` (connection, or a group the younger member chose).
        ANONYMOUS content (review 2, finding 1): age class only. An adult never sees a younger member's anonymous
        content; younger members see each other's. teen_pair_allowed depends on relations either side can change
        (disconnect, leave a group), so an adult could drop one younger connection, reload and see which anonymous
        posts vanished: that names the author."""
        if author_id == self.user_id or not self._is_minor(author_id):
            return True
        if anonymous:
            return self._is_minor(self.user_id)
        if author_id not in self._teen:
            from agora.modules.moderation import api as mod

            self._teen[author_id] = bool(mod.teen_pair_allowed(self.db, self.user_id, author_id))
        return self._teen[author_id]

    def connected_to(self, author_id: str) -> bool:
        """The viewer and the author are connected (one read of the viewer's own connections per request)."""
        if self._my_connections is None:
            from agora.modules.requests import api as req

            self._my_connections = set(req.connections_of(self.db, self.user_id))
        return author_id in self._my_connections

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
        self.load_communities([slug])
        return self._live[slug]

    def load_communities(self, slugs: Iterable[str | None]) -> None:
        """Whether each community is live, and its name, in one query for all that are not known yet."""
        new = {s for s in slugs if s and s not in self._live}
        if not new:
            return
        rows = {c.slug: c for c in self.db.execute(select(
            QuestionCommunity.slug, QuestionCommunity.status, QuestionCommunity.name).where(QuestionCommunity.slug.in_(new)))}
        for s in new:
            self._live[s] = s in rows and rows[s].status == "approved"
            self.community_names.setdefault(s, rows[s].name if s in rows else s)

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
    def sees_person(self, author_id: str | None, anonymous: bool = False) -> bool:
        """Content by this author may be shown to the viewer (ignoring audience). For anonymous content the viewer's
        own blocks and mutes are not consulted (they would unmask the author, audit P2-2); the author's account state
        and the teen rule by age class only (teen_ok) apply: nothing the viewer or author can toggle between them."""
        if author_id == self.user_id:
            return True
        if not self.author_active(author_id, anonymous):
            return False
        assert author_id is not None
        if not anonymous and (author_id in self.blocked or author_id in self.muted):
            return False
        return self.teen_ok(author_id, anonymous)

    def shadowed(self, p: QuestionPost) -> bool:
        """The post was written to reach this viewer while they had blocked or muted its writer (or the teen rule kept
        them apart); decided once, when it was written."""
        return p.author_id != self.user_id and self.user_id in (p.shadow_for or [])

    def in_audience(self, q: Question) -> bool:
        if q.author_id == self.user_id:
            return True
        if q.audience == "group":
            return self.in_group(q.group_id)
        if q.audience == "connections":
            return bool(q.author_id) and self.connected_to(q.author_id or "")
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
        if not self.sees_person(q.author_id, bool(q.anonymous)) or not self.in_audience(q):
            return False
        if not self.community_live(q.community) and (for_list or q.author_id != self.user_id):
            return False
        return not (for_list and q.author_id != self.user_id and self.text_muted(q.title, q.body))

    def sees_post(self, p: QuestionPost, community: str | None = None) -> bool:
        """`community`: the question's community, so its admins still see what they removed (to restore it)."""
        if self.shadowed(p):
            return False
        if p.status == "removed" and p.removed_by == "community" and p.author_id != self.user_id \
                and self.is_admin(community):
            return self.sees_person(p.author_id, bool(p.anonymous))
        if p.status != "visible":
            return p.author_id == self.user_id and p.status == "removed"
        if p.author_id != self.user_id and self.text_muted(p.body):
            return False
        return self.sees_person(p.author_id, bool(p.anonymous))


def may_reach(db: Session, a: str, b: str | None) -> bool:
    if not b or a == b:
        return True
    from agora.modules.moderation import api as mod

    return bool(mod.may_reach(db, a, b))


def anonymous_standing(db: Session, q: Question, user_id: str) -> str | None:
    """Is this member already unnamed on this thread: "asker" (they asked it anonymously), "replied" (they posted in it
    anonymously) or None. A new post then stays anonymous unless the request says otherwise, so a quick "thanks" does
    not put their name next to what they wrote without it."""
    if q.anonymous and q.author_id == user_id:
        return "asker"
    mine = db.scalar(select(QuestionPost.id).where(QuestionPost.question_id == q.id, QuestionPost.author_id == user_id,
                                                   QuestionPost.anonymous.is_(True)).limit(1))
    return "replied" if mine else None


def shadow_for(db: Session, user_id: str, q: Question, parent: QuestionPost | None, anonymous: bool) -> list[str]:
    """Who this new post must never reach (rules.py, audit P2-2/P2-10). Answers and replies notify the question's
    author and the parent's author: that is contact. A NAMED author the writer may not reach refuses the post (403).
    An ANONYMOUS author is never revealed by a refusal: the post is accepted and shadowed for them instead.
    Review C1: mutes never shadow (a mute filters only the muter's reading of NAMED content and never changes what a
    writer can observe), and a reply inherits its parent's shadow list, so a reply under a post hidden from someone
    never reaches them either. Shadowing changes nothing anyone but the shadowed person sees (shadow.py)."""
    out: list[str] = []
    for author, anon in ((q.author_id, bool(q.anonymous)), (parent.author_id if parent else None,
                                                             bool(parent.anonymous) if parent else False)):
        if not author or author == user_id or author in out:
            continue
        if not may_reach(db, user_id, author):
            if not anon:
                raise Forbidden("you can't post in this thread")
            out.append(author)
    for inherited in (parent.shadow_for or []) if parent is not None else []:
        if inherited != user_id and inherited not in out:
            out.append(inherited)
    return out


def author_card(db: Session, viewer: Viewer, author_id: str | None, anonymous: bool) -> dict[str, Any] | None:
    """What the viewer sees of an author. Anonymous posts show no id or name to anyone but the author.
    Only fields the author lets this viewer see (profile.api.visible_profile)."""
    if author_id is None:
        return {"user_id": None, "display_name": "Former member", "anonymous": False, "mine": False}
    mine = author_id == viewer.user_id
    if anonymous and not mine:
        return {"user_id": None, "display_name": "Anonymous member", "anonymous": True, "mine": False}
    cached = viewer.cards.get(author_id)
    if cached:  # prefetched for a list (Viewer.prefetch): no query per row
        out = {"user_id": author_id, "display_name": cached.get("display_name") or "", "anonymous": anonymous,
               "mine": mine}
        out.update({k: cached[k] for k in ("career_stage", "fields") if k in cached})
        return out
    u = db.get(User, author_id)
    out = {"user_id": author_id, "display_name": u.display_name if u else "", "anonymous": anonymous, "mine": mine}
    from agora.modules.profile import api as prof

    p = prof.visible_profile(db, author_id, viewer.user_id)
    if p:
        out["display_name"] = p.get("display_name") or out["display_name"]
        for k in ("career_stage", "fields"):
            if k in p:
                out[k] = p[k]
    return out
