"""Write-time shadowing without oracles (review C1).

A post written to reach someone it may not reach (rules.shadow_for) is stored with `shadow_for = [that person]`.
Everything that anybody else can observe is computed exactly as for any other post: `answer_count`,
`last_activity_at` (so the "active" sort and the "unanswered" filter), similar, search, notifications to third
parties, the writer's own views, export, edit and delete answers, moderation. Only the shadowed person's OWN
rendering differs, and it is self-consistent: their counts leave out the answers they cannot see and their
"last activity" ignores the moment a hidden post was written. Nothing they do in their view changes anything anyone
else sees.

One query per request finds the viewer's shadowed posts (usually none); corrections are computed only for the
questions those posts sit in.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from .models import Question, QuestionPost

if TYPE_CHECKING:
    from .rules import Viewer


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def posts_shadowed_for(db: Session, user_id: str) -> list[QuestionPost]:
    """Every post whose writer must never reach `user_id` (their own posts never count)."""
    pattern = f'%"{user_id}"%'
    rows = db.scalars(select(QuestionPost).where(QuestionPost.shadow_for.is_not(None),
                                                 cast(QuestionPost.shadow_for, String).like(pattern)))
    return [p for p in rows if user_id in (p.shadow_for or []) and p.author_id != user_id]


def by_question(v: Viewer) -> dict[str, list[QuestionPost]]:
    """The viewer's shadowed posts grouped by question (cached on the Viewer for the request)."""
    if v.shadow_index is None:
        idx: dict[str, list[QuestionPost]] = {}
        for p in posts_shadowed_for(v.db, v.user_id):
            idx.setdefault(p.question_id, []).append(p)
        v.shadow_index = idx
    return v.shadow_index


def answer_count(v: Viewer, q: Question) -> int:
    """`answer_count` as this viewer sees it: the global count minus visible answers hidden from them."""
    hidden = sum(1 for p in by_question(v).get(q.id, []) if p.kind == "answer" and p.status == "visible")
    return max(0, (q.answer_count or 0) - hidden)


def last_activity(v: Viewer, q: Question) -> datetime | None:
    """`last_activity_at` as this viewer sees it. If the latest bump was a post hidden from them, the time of the
    latest post they could see (or the question's own time) is used instead."""
    mine = by_question(v).get(q.id)
    glob = _aware(q.last_activity_at)
    if not mine or glob is None:
        return glob
    newest_hidden = max((_aware(p.created_at) for p in mine), default=None)
    if newest_hidden is None or glob > newest_hidden:
        return glob  # something they can see (an accept, a later post) happened after the hidden post
    hidden_ids = [p.id for p in mine]
    seen = v.db.scalar(select(func.max(QuestionPost.created_at)).where(
        QuestionPost.question_id == q.id, QuestionPost.id.not_in(hidden_ids)))
    return max(x for x in (_aware(q.created_at), _aware(seen)) if x is not None)


def affected(v: Viewer) -> set[str]:
    """Question ids whose counters this viewer sees corrected."""
    return set(by_question(v))


def forget_user(db: Session, user_id: str) -> None:
    """Account erasure: the member's id leaves every `shadow_for` list (least data). The posts stay as they are for
    everyone else."""
    for p in posts_shadowed_for(db, user_id):
        p.shadow_for = [u for u in (p.shadow_for or []) if u != user_id]
    db.flush()
