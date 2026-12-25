"""Career stages: the one list the API, the web, matching and badges use, and the older spellings it maps.
`web/src/lib/careerStages.ts` mirrors the ids (tests/profile/test_stages.py keeps them the same)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

STAGES: dict[str, str] = {  # id -> label
    "undergrad": "Undergraduate", "masters": "Master's", "phd": "PhD", "student": "Student", "postdoc": "Postdoc",
    "faculty": "Faculty", "industry": "Industry", "independent": "Independent", "retired": "Retired", "other": "Other",
}
ALIASES = {"phd_student": "phd", "phd student": "phd", "doctoral": "phd", "masters_student": "masters",
           "master": "masters", "master's": "masters", "undergraduate": "undergrad", "professor": "faculty"}
# Badge wording for the stages that earn a career badge ("industry" has its own badge).
BADGE_LABELS = {"phd": "PhD student", "postdoc": "Postdoc", "faculty": "Faculty"}


def canonical(value: str) -> str:
    """The stage id for `value`; a value nobody knows is kept as written (nothing a member chose is lost)."""
    key = value.strip().lower()
    key = ALIASES.get(key, key)
    return key if key in STAGES else value


def label(value: Any) -> str:
    """What to show a member for a stored stage; "" when not set."""
    stage = canonical(str(value or ""))
    text = STAGES.get(stage) or stage.replace("_", " ")
    return text[:1].upper() + text[1:]


class CareerStage(TypeDecorator):
    """A string column that always reads and writes the current stage ids, so old rows need no rewrite."""

    impl = String(32)
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: Any) -> str | None:
        return None if value is None else canonical(value)[:32]

    def process_result_value(self, value: str | None, dialect: Any) -> str | None:
        return None if value is None else canonical(value)
