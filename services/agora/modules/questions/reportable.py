"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface, Waiting

from .models import Question, QuestionCommunity, QuestionCommunityBan, QuestionPost


def _remove(kind: str) -> Callable[[Session, Any, str], None]:
    def do(db: Session, row: Any, reason: str) -> None:
        from .staffops import staff_set_removed

        staff_set_removed(db, kind, row.id, True, reason)
    return do


def _restore(kind: str) -> Callable[[Session, Any], None]:
    def do(db: Session, row: Any) -> None:
        from .staffops import staff_set_removed

        staff_set_removed(db, kind, row.id, False, "")
    return do


def _suspend(db: Session, c: Any, reason: str) -> None:
    c.status = "suspended"


SURFACES = [
    Surface("question", "Question", Question, text=("title", "body", "fields", "tags"), author="author_id",
            anonymous=lambda q: bool(q.anonymous), hide=_remove("question"), unhide=_restore("question"), keep=("status",),  # a closed one comes back closed
            other={"removed_reason": "written by staff or a community admin",
                   "community": "the short name of a community"}),
    Surface("post", "Answer or reply", QuestionPost, text=("body",), author="author_id", anonymous=lambda p: bool(p.anonymous),
            hide=_remove("post"), unhide=_restore("post"),
            other={"removed_reason": "written by staff or a community admin", "shadow_for": "ids"}),
    Surface("community", "Community", QuestionCommunity, text=("name", "description", "rules", "fields", "pending_edit"),
            hide=_suspend, keep=("status",), other={"review_note": "written by staff"}),
    Surface("ban", "Reason for a community ban", QuestionCommunityBan, text=("reason",), author="banned_by"),
]
NOT_SHOWN = {"questions_community_ban_handles": "the same reason again, for the community's admins"}
WAITING = [Waiting("Communities to review", QuestionCommunity, lambda: [QuestionCommunity.status == "pending"], href="/questions/review")]
