"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import LedgerAgreement, LedgerAgreementVersion, LedgerContribution, LedgerReview

SURFACES = [
    Surface("agreement", "Group agreement", LedgerAgreement, text=("title", "end_reason")),
    Surface("version", "Text of a group agreement", LedgerAgreementVersion, text=("sections", "change_note", "returned"),
            fixed="People signed this text, so it stays. The group can replace it; act on the account if needed.",
            other={"authorship_order": "ids", "parties": "ids", "sealed_text": "the same text as signed"},
            within=("agreement", "agreement_id")),
    Surface("contribution", "Entry in the ledger", LedgerContribution, text=("description", "links"), author="user_id",
            other={"subject_id": "an id", "hashes": "fingerprints of files", "credit_roles": "from a fixed list"}),
    Surface("review", "Note on a ledger entry", LedgerReview, text=("note",), author="user_id",
            within=("contribution", "contribution_id")),
]
NOT_SHOWN = {"ledger_credit_mappings": "from a fixed list"}
