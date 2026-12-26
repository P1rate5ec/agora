"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import CMContribution, CMCoop, CMDecision, CMInvite, CMLicense, CMRound, CMStatement  # noqa: F401


def _coop_owner(db: Session, row: Any) -> str | None:
    coop = db.get(CMCoop, row.coop_id)
    return coop.created_by if coop is not None else None


SURFACES = [
    Surface("coop", "Model co-op", CMCoop, text=("name", "purpose", "base_model"),
            other={"rulebook": "numbers and choices the groups voted on", "training_location": "one of a fixed list"}),
    Surface("contribution", "Co-op contribution", CMContribution, text=("name", "descriptor", "note"),
            wipe=("name", "descriptor", "note"), author="submitted_by"),
    Surface("decision", "Co-op decision", CMDecision, text=("title", "payload", "outcome"), wipe=("title", "outcome"),
            stays={"payload": "what the groups vote on: changing it would change the vote"},
            author="proposer_id", other={"voters": "ids", "units": "numbers", "result": "numbers"}),
    Surface("round", "Training round note", CMRound, text=("note",), author="reported_by",
            other={"location": "where it ran", "weights": "numbers", "changes": "ids and reasons from a fixed list"}),
    Surface("licence", "Co-op licence", CMLicense, text=("licensee", "terms"), author=_coop_owner),
    Surface("statement", "Co-op statement", CMStatement, text=("lines",), author=_coop_owner,
            fixed="Money statements are records the groups voted on. Act on the account, or ask the groups to correct it.",
            within=("coop", "coop_id"),
            other={"period": "a month"}),
]
NOT_SHOWN = {
    "coopmodel_versions": "worked out by Agora from the round and the vote",
    "coopmodel_purges": "file names already listed as contributions",
}
