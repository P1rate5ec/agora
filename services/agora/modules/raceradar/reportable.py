"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import RadarFingerprint


def _read(db: Session, f: Any) -> dict[str, Any]:
    from .keyed import open_label

    return {"label": open_label(f.label)}


def _stop(db: Session, f: Any, reason: str) -> None:
    f.active = False


SURFACES = [
    Surface("watch", "Race Radar watch", RadarFingerprint, text=("label",), read=_read, hide=_stop, keep=("active",),
            other={"keyword_hashes": "codes", "phrase_hashes": "codes", "categories": "from a fixed list"}),
]
NOT_SHOWN = {"raceradar_alerts": "public details of a paper", "raceradar_overlaps": "ids", "raceradar_keys": "keys"}
