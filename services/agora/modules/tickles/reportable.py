"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import Tickle, TickleBranch, TickleCanon, TickleEvidence, TickleProposal, TickleRevision


def _settle(target: str) -> Callable[[Session, Any], None]:
    def done(db: Session, row: Any) -> None:
        from .moderate import _clear

        _clear(db, target, row.id)
    return done


def _strike(db: Session, c: Any, reason: str) -> None:
    c.removed = True


SURFACES = [
    Surface("tickle", "Tickle", Tickle, text=("title", "premise"), settle=_settle("tickle"), after=_settle("tickle")),
    Surface("proposal", "Tickle proposal", TickleProposal, text=("text", "branch_name"), author="proposer_id",
            settle=_settle("proposal"), after=_settle("proposal")),
    Surface("canon", "Tickle canon entry", TickleCanon, text=("text",), author="author_id", hide=_strike, keep=("removed",),
            settle=_settle("canon"), after=_settle("canon")),
    Surface("revision", "Earlier wording of a canon entry", TickleRevision, text=("text",), author="author_id",
            within=("canon", "canon_id")),
    Surface("branch", "Tickle branch", TickleBranch, text=("name",),
            within=("proposal", "id", "branch_id")),
    Surface("evidence", "Tickle evidence", TickleEvidence, text=("title", "url", "note"), author="user_id",
            settle=_settle("evidence"), after=_settle("evidence")),
]
