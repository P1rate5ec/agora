"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import MPPing, MPRequest, Opportunity, OpportunityAsk, ReplicationChallenge, ReplicationResult

SURFACES = [
    Surface("request", "Missing Piece request", MPRequest, author="author_id",
            text=("title", "description", "skills", "field", "resolution_note"), other={"offers": "from a fixed list"}),
    Surface("reply", "Answer to a Missing Piece request", MPPing, text=("note", "why"), author="user_id"),
    Surface("opportunity", "Opportunity", Opportunity, text=("title", "description", "fields", "url"), author="poster_id"),
    Surface("ask", "Invitation to team up", OpportunityAsk, text=("why",), author="asker_id"),
    Surface("challenge", "Replication challenge", ReplicationChallenge, text=("title", "description", "code_url", "data_url"),
            author="owner_id"),
    Surface("result", "Replication result", ReplicationResult, text=("report", "owner_response"), author="user_id",
            other={"artifact_hashes": "fingerprints of files"}),
]
