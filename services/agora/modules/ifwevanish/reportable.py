"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import IwvBeneficiary, IwvDeposit, IwvVersion


def _depositor(db: Session, row: Any) -> str | None:
    d = db.get(IwvDeposit, row.deposit_id)
    return d.company_id if d is not None else None


SURFACES = [
    Surface("deposit", "Deposit", IwvDeposit, text=("title", "trigger"), wipe=("title", "trigger.evidence"), author="company_id",
            other={"ciphertext": "encrypted", "ciphertext_location": "where the encrypted copy is", "owner_envelope": "encrypted",
                   "notices": "Agora's own log", "history": "Agora's own log"}),
    Surface("version", "Note on a deposit version", IwvVersion, text=("note",), author=_depositor,
            within=("deposit", "deposit_id")),
    Surface("licence", "Licence reference in a deposit", IwvBeneficiary, text=("licence_ref",), author=_depositor,
            within=("deposit", "deposit_id")),
]
NOT_SHOWN = {"ifwevanish_agents": "encrypted key pieces", "ifwevanish_handovers": "encrypted key pieces"}
