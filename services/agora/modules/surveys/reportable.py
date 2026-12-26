"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface, Waiting

from .models import Survey, SurveyComment, SurveyResponse


def _remove(db: Session, s: Any, reason: str) -> None:
    from .taking import moderate

    moderate(db, s.id, "remove")


def _stays(db: Session, s: Any) -> None:
    from .taking import moderate

    if s.status == "paused":  # enough members reported it: it waited for this decision
        moderate(db, s.id, "restore")
    else:
        s.reports = 0


def _remove_comment(db: Session, c: Any, reason: str) -> None:
    c.status = "removed"


def _leave_out(db: Session, r: Any, reason: str) -> None:
    r.excluded = True


SURFACES = [
    Surface("survey", "Survey", Survey, author="owner_id", aliases=("survey",), hide=_remove, keep=("status",), settle=_stays,
            text=("title", "description", "questions", "consent_text", "ethics", "sponsor_name"),
            other={"targeting": "fields and topics from a list", "review_note": "written by staff",
                   "salt": "a key", "review_reason": "from a fixed list"}),
    Surface("comment", "Survey comment", SurveyComment, text=("text",), author="author_id", aliases=("survey_comment",),
            hide=_remove_comment, keep=("status",)),
    Surface("answer", "Answer to a survey", SurveyResponse, text=("answers",), wipe=("answers",), author=lambda db, r: None, anonymous=True),
]
NOT_SHOWN = {"surveys_prefs": "the member's own choices", "surveys_reports": "reports themselves, for staff only"}
WAITING = [Waiting("Ads to review", Survey, lambda: [Survey.status == "in_review", Survey.review_status == "pending"], since="updated_at"),
           Waiting("Surveys paused by reports", Survey, lambda: [Survey.status == "paused", Survey.reports > 0], since="updated_at")]
