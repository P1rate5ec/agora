"""Tables for Questions, Agora's open-questions forum.

No edit history is kept on purpose (OPSEC): when a researcher edits out something they did not mean to share, the old
text is gone, not kept in a revision table. No view counts or "who read this" rows are stored either.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class Question(Base, IdMixin, TimestampMixin):
    __tablename__ = "questions_questions"
    __table_args__ = (Index("ix_questions_questions_created_at", "created_at"),)  # newest first, and the time windows

    # None once the author's account is erased (the thread stays for the people who answered).
    author_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    fields: Mapped[list] = mapped_column(JSONType, default=list)  # up to 3 research fields, as typed (trimmed)
    tags: Mapped[list] = mapped_column(JSONType, default=list)  # up to 5 lower-case slugs
    # members: every signed-in member; connections: the author's connections; group: members of group_id.
    audience: Mapped[str] = mapped_column(String(16), default="members", index=True)
    group_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    community: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)  # an approved community's slug
    anonymous: Mapped[bool] = mapped_column(Boolean, default=False)
    # open | closed (author stopped new answers) | removed (moderators, legal floor) | deleted (author or erasure)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    accepted_post_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    answer_count: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[int] = mapped_column(Integer, default=0, index=True)  # ups - downs
    ups: Mapped[int] = mapped_column(Integer, default=0)
    downs: Mapped[int] = mapped_column(Integer, default=0)
    hot: Mapped[float] = mapped_column(Float, default=0.0, index=True)  # ranking.hot(score, created_at)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    removed_reason: Mapped[str] = mapped_column(String(200), default="")
    removed_by: Mapped[str] = mapped_column(String(16), default="")  # staff | community ("" when not removed)


class QuestionPost(Base, IdMixin, TimestampMixin):
    """An answer (parent_id None) or a reply (parent_id = the answer or reply it answers). A reply on the question
    itself has kind "reply" and parent_id None."""

    __tablename__ = "questions_posts"

    question_id: Mapped[str] = mapped_column(String(64), index=True)
    author_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    kind: Mapped[str] = mapped_column(String(8), default="answer")  # answer | reply
    parent_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    depth: Mapped[int] = mapped_column(Integer, default=0)  # 0 = answer or reply to the question
    body: Mapped[str] = mapped_column(Text, default="")
    anonymous: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="visible", index=True)  # visible | removed | deleted
    score: Mapped[int] = mapped_column(Integer, default=0)
    ups: Mapped[int] = mapped_column(Integer, default=0)
    downs: Mapped[int] = mapped_column(Integer, default=0)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    removed_reason: Mapped[str] = mapped_column(String(200), default="")
    removed_by: Mapped[str] = mapped_column(String(16), default="")
    # Audit P2-2/P2-10: ids of the people this post must never reach (an anonymous question's or parent's author who
    # had blocked or muted the writer, or whom the teen rule keeps apart, when it was written). Fixed at write time.
    shadow_for: Mapped[list | None] = mapped_column(JSONType, nullable=True, default=list)


class QuestionVote(Base, IdMixin, TimestampMixin):
    """One vote per member per question or post. Votes are never shown per person, only as a score."""

    __tablename__ = "questions_votes"
    __table_args__ = (UniqueConstraint("target_id", "user_id", name="uq_questions_vote"),)

    target_kind: Mapped[str] = mapped_column(String(8))  # question | post
    target_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    value: Mapped[int] = mapped_column(Integer)  # +1 or -1


class QuestionFollow(Base, IdMixin, TimestampMixin):
    """Follow a question: notified of new answers and of the accepted answer. Private (nobody sees who follows)."""

    __tablename__ = "questions_follows"
    __table_args__ = (UniqueConstraint("question_id", "user_id", name="uq_questions_follow"),)

    question_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)


class QuestionCommunityJoin(Base, IdMixin, TimestampMixin):
    """A member joined a community (a/<slug>). Private: nobody sees who joined, only a count."""

    __tablename__ = "questions_community_joins"
    __table_args__ = (UniqueConstraint("slug", "user_id", name="uq_questions_community_join"),)

    slug: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)


class QuestionCommunity(Base, IdMixin, TimestampMixin):
    """A community (Agora's subreddit), shown as a/<slug>. Members request one; Agora staff approve it before it goes
    live. Its admins set the description and rules, remove posts in it and ban members from posting in it."""

    __tablename__ = "questions_communities"

    slug: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(500), default="")
    rules: Mapped[str] = mapped_column(Text, default="")
    fields: Mapped[list] = mapped_column(JSONType, default=list)  # research fields it is about (discovery)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending|approved|rejected|suspended
    created_by: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str] = mapped_column(String(500), default="")
    member_count: Mapped[int] = mapped_column(Integer, default=0)
    # Audit P2-8: an admin's change of name, description or rules after approval waits here for staff
    # ({name?, description?, rules?, by, at}); the approved text stays live until staff accept it.
    pending_edit: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class QuestionCommunityRole(Base, IdMixin, TimestampMixin):
    """Community admins. The member who requested it is its owner; owners and admins can add admins."""

    __tablename__ = "questions_community_roles"
    __table_args__ = (UniqueConstraint("slug", "user_id", name="uq_questions_community_role"),)

    slug: Mapped[str] = mapped_column(String(40), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(8), default="admin")  # owner | admin
    added_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class QuestionCommunityBan(Base, IdMixin, TimestampMixin):
    """A member banned from posting, answering and voting in one community (they can still read it)."""

    __tablename__ = "questions_community_bans"
    __table_args__ = (UniqueConstraint("slug", "user_id", name="uq_questions_community_ban"),)

    slug: Mapped[str] = mapped_column(String(40), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(String(300), default="")
    banned_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Banned from an anonymous post: the ban list never names them to the community's admins.
    from_anonymous: Mapped[bool] = mapped_column(Boolean, default=False)


class QuestionCommunityBanHandle(Base, IdMixin, TimestampMixin):
    """Audit P2-3: what a community's admins see of a ban. One fresh handle per ban request, so two bans of the same
    person (one from an anonymous post) never share an id. The member stays banned (`QuestionCommunityBan`) while any
    live (non-inert) handle for them remains. `inert`: the post's writer is an admin of the community (or the
    banning admin); such a ban changes nothing and goes to staff, but answers the same as any other."""

    __tablename__ = "questions_community_ban_handles"

    slug: Mapped[str] = mapped_column(String(40), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)  # never returned to community admins
    source_kind: Mapped[str] = mapped_column(String(8), default="post")  # question | post
    source_id: Mapped[str] = mapped_column(String(64), default="")
    reason: Mapped[str] = mapped_column(String(300), default="")
    banned_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    from_anonymous: Mapped[bool] = mapped_column(Boolean, default=False)
    inert: Mapped[bool] = mapped_column(Boolean, default=False)


class QuestionSave(Base, IdMixin, TimestampMixin):
    """A member saved (bookmarked) a question for later. Private to that member: never counted, never shown to the
    author or anyone else, no event or notification. In the member's export; erased with the account."""

    __tablename__ = "questions_saves"
    __table_args__ = (UniqueConstraint("question_id", "user_id", name="uq_questions_save"),)

    question_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
