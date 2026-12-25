"""Outcome counts for staff (never ids, names or content): is the vault used, shared, opened and recoverable?"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from .models import (
    VaultAccess,
    VaultBackup,
    VaultEntry,
    VaultKey,
    VaultRecoveryRequest,
    VaultRecoverySet,
    VaultShare,
)


def outcomes(db: Session, days: int = 30) -> dict[str, int]:
    since = utcnow() - timedelta(days=days)

    def n(*where, of=None) -> int:
        return int(db.execute(select(func.count(of) if of is not None else func.count()).where(*where)).scalar_one())

    return {
        "days": days,
        "members_with_key": n(VaultKey.id.is_not(None)),
        "members_with_recovery_key": n(VaultBackup.id.is_not(None)),
        "members_with_trusted_contacts": n(VaultRecoverySet.id.is_not(None)),
        "entries_created": n(VaultEntry.created_at >= since),
        "members_adding_entries": n(VaultEntry.created_at >= since, of=VaultEntry.owner_id.distinct()),
        "entries_waiting_for_a_seal": n(VaultEntry.seal_id.is_(None)),
        "shares_made": n(VaultShare.created_at >= since),
        "shares_opened": n(VaultAccess.at >= since, VaultAccess.action == "view", of=VaultAccess.share_id.distinct()),
        "recoveries_started": n(VaultRecoveryRequest.created_at >= since),
        "recoveries_completed": n(VaultRecoveryRequest.created_at >= since, VaultRecoveryRequest.status == "completed"),
    }
