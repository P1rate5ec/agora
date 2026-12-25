"""Functions other modules may call. See README.md."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import lifecycle, profiles

PERIODIC_JOBS = [("proam.tick", lifecycle.tick, 3600)]


def hobbyist_tier(db: Session, user_id: str) -> str | None:
    """Quality tier earned by accepted work (newcomer|contributor|regular|trusted), or None without a profile."""
    prof = profiles.profile_of(db, user_id)
    return prof.tier if prof else None


def export_user_data(db: Session, user_id: str) -> dict:
    return lifecycle.export_for(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    lifecycle.delete_for(db, user_id)
