"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import IPChange, IPEdge, IPRecord, IPTerms, IPTitle, IPVersion

SURFACES = [
    Surface("record", "Registered work", IPRecord, text=("title", "description", "license_text", "contributors"),
            author="owner_id", other={"meta": "settings"}),
    Surface("title", "Registered title", IPTitle, text=("title", "ownership_basis"),
            other={"owners": "ids and shares", "cosigned_by": "ids", "meta": "settings"}),
    Surface("source", "Source of a registered title", IPEdge, text=("external", "evidence", "consent_ref"),
            wipe=("external", "evidence", "consent_ref"), author="added_by",
            other={"licence": "from a fixed list"}),
    Surface("terms", "Licence terms", IPTerms, text=("custom_text",), author="attached_by", other={"properties": "from a fixed list"}),
    Surface("version", "Note on a version", IPVersion, text=("note",),
            within=("record", "item_id")),
    Surface("change", "Proposed change to a title", IPChange, text=("payload",), author="proposed_by",
            fixed="A proposed change belongs to the record of the title. Decline it, or act on the account.",
            other={"needed": "ids", "agreed": "ids",
                   "base": "an id"}),
]
NOT_SHOWN = {"ipregistry_events": "the registry's own log"}
