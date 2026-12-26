"""What an agent can ask to spend on, in the exact strings the paying modules send, with plain labels for the owner.

Escrow sends "escrow:<deal purpose>:<currency>"; Second Opinion sends "secondopinion". A purpose that is not listed here
still works (an exact string match), it just has no nicer label."""
from __future__ import annotations

import re
from typing import Any

CURRENCIES = ("USD", "EUR", "GBP", "CAD")
ESCROW_CURRENCIES = ("USD", "EUR", "GBP", "CAD")  # card deals; Bitcoin deals are never inside an allowance
ESCROW_DEALS = {"analysis": "Deals for data analysis", "dataset": "Deals for datasets", "hire": "Deals to hire someone",
                "replication_bounty": "Deals for replication bounties", "workspace": "Deals for workspaces",
                "other": "Other deals"}
SECOND_OPINION = "secondopinion"

_ESCROW = re.compile(r"^escrow:([a-z_]+):([A-Z]{3})$")
CURRENCY = re.compile(r"^[A-Z]{3}$")


def currency_in(purpose: str) -> str | None:
    """The currency an escrow purpose names, or None when the purpose does not say."""
    m = _ESCROW.match(purpose)
    return m.group(2) if m else None


def label(purpose: str) -> str:
    if purpose == SECOND_OPINION:
        return "Paid expert answers (Second Opinion)"
    m = _ESCROW.match(purpose)
    return ESCROW_DEALS.get(m.group(1), "Deals") if m else (purpose or "No purpose given")


def options() -> dict[str, Any]:
    """For the allowance editor: per currency, the purposes an owner can allow."""
    second = {"value": SECOND_OPINION, "label": label(SECOND_OPINION)}
    return {"currencies": [{"currency": c, "purposes": [second, *(
        [{"value": f"escrow:{k}:{c}", "label": v} for k, v in ESCROW_DEALS.items()] if c in ESCROW_CURRENCIES else [])]}
        for c in CURRENCIES]}
