"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface, Waiting

from .models import ContributionRequest, SplitPlan, WebhookInbox

SURFACES = [Surface("plan", "Cost-sharing plan", SplitPlan, text=("name",), other={"shares_bps": "numbers"})]
NOT_SHOWN = {
    "payments_checkouts": "payment data", "payments_contribution_requests": "payment data", "payments_webhook_inbox": "payment data",
    "payments_transactions": "money records, which must not change; written by Agora",
    "payments_ledger_entries": "money records, which must not change; written by Agora",
}
WAITING = [
    Waiting("Payment messages that need a person", WebhookInbox, lambda: [WebhookInbox.status.in_(("held", "dead"))], admin=True,
            since="received_at"),
    Waiting("Requests to the shared pool", ContributionRequest,
            lambda: [ContributionRequest.status == "open", ContributionRequest.pool_requested_at.is_not(None)], admin=True,
            since="pool_requested_at"),
]
