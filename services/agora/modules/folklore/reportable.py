"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface, Waiting

from .models import Statement


def _take_down(db: Session, st: Any, reason: str) -> None:
    st.prior_status = st.prior_status if st.status == "hidden" else st.status
    st.status = "taken_down"


def _stays(db: Session, st: Any) -> None:
    from .service import moderate

    if st.status == "hidden":  # enough members reported it: it waited for this decision
        moderate(db, st.id, "restore")


SURFACES = [
    Surface("statement", "Folklore statement", Statement, text=("scope_name", "text"), author="submitter_id", anonymous=True,
            aliases=("folklore_statement",), hide=_take_down, keep=("status", "prior_status"), settle=_stays),
]
NOT_SHOWN = {"folklore_reports": "reports themselves, for staff only"}
WAITING = [Waiting("Statements hidden by reports", Statement, lambda: [Statement.status == "hidden"], since="updated_at")]
