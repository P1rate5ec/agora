"""Two matching questions with a three-way privacy choice per answer. OFF unless `AGORA_MATCHING_QUESTIONS=on`.

The questions (asked in Discover and, later, in onboarding):
- `offers`: "What could you help someone with?" (a method, an instrument, a data set, a skill)
- `wants`: "What are you looking for?" (the same kinds of thing)

Each answer list carries one of three levels, chosen by the member:
- `shown`: used for matching AND may be named on a match card ("They offer X, which you asked for").
- `matching` (the default): used for matching, never shown to anybody, never named on a card.
- `off`: kept for the member, not used at all.

So a member can tell the matcher what they need without telling anyone else. What "used for matching" still gives
away: a person can land on the Missing Volume shelf because of a `matching` answer, so the viewer learns that some
need and offer fit, not which one. That is said next to the choice in the app.

Rules: at most `MAX_ITEMS` answers of `MAX_LEN` characters each; the text goes through `moderation.api.check_text`
(it can be shown to other members). The answers are in the member's data export and are removed on deletion. They
are never embedded and never sent to a language model. Only missing.py and evidence.py read them.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound

from .models import Answers

QUESTIONS_ENV = "AGORA_MATCHING_QUESTIONS"
MAX_ITEMS, MAX_LEN = 8, 80
LEVELS = ("shown", "matching", "off")
DEFAULT_LEVEL = "matching"
Level = Literal["shown", "matching", "off"]


def enabled() -> bool:
    return os.environ.get(QUESTIONS_ENV, "off").strip().lower() in {"on", "1", "true", "yes"}


@dataclass(frozen=True)
class Given:
    """One member's answers as the matcher may use them: `offers`/`wants` are empty when the level is `off`;
    `show_*` says whether a card may name them."""

    offers: tuple[str, ...] = ()
    wants: tuple[str, ...] = ()
    show_offers: bool = False
    show_wants: bool = False


NOTHING = Given()


def _clean(items: list[str] | None) -> list[str] | None:
    if items is None:
        return None
    out: list[str] = []
    for item in items:
        item = " ".join(str(item).split())[:MAX_LEN]
        if item and item.lower() not in {o.lower() for o in out}:
            out.append(item)
    return out[:MAX_ITEMS]


class MatchAnswersIn(BaseModel):
    """All optional: send only what changed."""

    offers: list[str] | None = Field(default=None, max_length=40)
    wants: list[str] | None = Field(default=None, max_length=40)
    levels: dict[Literal["offers", "wants"], Level] | None = None

    @field_validator("offers", "wants")
    @classmethod
    def _lists(cls, v: list[str] | None) -> list[str] | None:
        return _clean(v)


def _level(row: Answers, name: str) -> str:
    lvl = (row.levels or {}).get(name)
    return lvl if lvl in LEVELS else DEFAULT_LEVEL


def _row(db: Session, user_id: str) -> Answers | None:
    return db.execute(select(Answers).where(Answers.user_id == user_id)).scalar_one_or_none()


def view(db: Session, user_id: str) -> dict:
    """The member's own answers and choices (only ever returned to the member)."""
    if not enabled():
        return {"enabled": False}
    row = _row(db, user_id)
    return {
        "enabled": True,
        "offers": list(row.offers or []) if row else [],
        "wants": list(row.wants or []) if row else [],
        "levels": {n: (_level(row, n) if row else DEFAULT_LEVEL) for n in ("offers", "wants")},
        "limits": {"items": MAX_ITEMS, "length": MAX_LEN},
    }


def _check(texts: list[str]) -> None:
    """Refuse text that moderation refuses. Fails closed: if the check cannot run, nothing is saved."""
    if not texts:
        return
    from agora.modules.moderation import api as moderation

    allowed, reasons = moderation.check_text("\n".join(texts))
    if not allowed:
        raise BadRequest("this text is not allowed: " + ", ".join(reasons))


def save(db: Session, user_id: str, data: MatchAnswersIn) -> dict:
    if not enabled():
        raise NotFound("not available")
    _check([*(data.offers or []), *(data.wants or [])])
    row = _row(db, user_id)
    if row is None:
        row = Answers(user_id=user_id, offers=[], wants=[], levels={})
        db.add(row)
    if data.offers is not None:
        row.offers = data.offers
    if data.wants is not None:
        row.wants = data.wants
    if data.levels:
        row.levels = {**(row.levels or {}), **data.levels}  # reassign so the JSON column is seen as changed
    db.flush()
    return view(db, user_id)


def given(db: Session, user_ids: list[str]) -> dict[str, Given]:
    """What the matcher may use, per member. Empty when the questions are switched off."""
    if not enabled() or not user_ids:
        return {}
    out: dict[str, Given] = {}
    for i in range(0, len(user_ids), 500):
        for row in db.execute(select(Answers).where(Answers.user_id.in_(user_ids[i:i + 500]))).scalars():
            lo, lw = _level(row, "offers"), _level(row, "wants")
            out[row.user_id] = Given(
                offers=tuple(row.offers or []) if lo != "off" else (),
                wants=tuple(row.wants or []) if lw != "off" else (),
                show_offers=lo == "shown", show_wants=lw == "shown")
    return out


def export_for(db: Session, user_id: str) -> dict | None:
    row = _row(db, user_id)
    if row is None:
        return None
    return {"offers": list(row.offers or []), "wants": list(row.wants or []),
            "levels": {n: _level(row, n) for n in ("offers", "wants")}}


def delete_for(db: Session, user_id: str) -> None:
    db.execute(delete(Answers).where(Answers.user_id == user_id))
