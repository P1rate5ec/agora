"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import GovDispute, GovMediationNote, GovMediator, GovProposal

SURFACES = [
    Surface("proposal", "Group vote", GovProposal, text=("title", "payload"), wipe=("title",),
            stays={"payload": "what the group votes on: changing it would change the vote"}, author="proposer_id",
            other={"rules": "numbers", "result": "numbers", "handler_result": "Agora's own words",
                   "action": "from a fixed list", "eligible": "ids"}),
    Surface("dispute", "Group dispute", GovDispute, text=("statement", "resolution"), author="opened_by",
            other={"responses": "accept or reject per person",
                   "parties": "ids", "outcome": "from a fixed list"}),
    Surface("mediation_note", "Mediator's note", GovMediationNote, text=("note",), author="mediator_id",
            within=("dispute", "dispute_id")),
    Surface("mediator", "Mediator introduction", GovMediator, text=("note",), author="user_id",
            within=("dispute", "user_id", "mediator_id")),
]
NOT_SHOWN = {"governance_charters": "numbers and choices from a fixed list"}
