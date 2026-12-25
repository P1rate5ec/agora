"""Functions other modules may call. See README.md."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import allowance, service, signing, terms


def record_test(db: Session, agent_id: str, test_kind: str, name: str, result: str, evidence_ref: str = "", agent_version: str = "") -> str:
    """Record a test result on an agent's passport (House Exam, Signed Skills, ...). Returns the record id."""
    return service.record_test(db, agent_id, test_kind, name, result, evidence_ref, agent_version)


def authorize_spend(db: Session, agent_id: str, amount_minor: int, purpose: str, counterparty_id: str | None,
                    approval_id: str | None = None, currency: str | None = None) -> dict[str, Any]:
    """{"allowed": bool, "reason": str, "needs_human": bool, ...}. Reserves the amount when allowed. No money moves here.
    Pass `currency` unless the purpose names it ("escrow:dataset:USD"): without it a mismatch cannot be noticed."""
    return allowance.authorize_spend(db, agent_id, amount_minor, purpose, counterparty_id, approval_id, currency)


def agent_id_for_user(db: Session, user_id: str) -> str | None:
    """Map an acting agent's User id (what `Principal.user_id` holds) to the agent id allowances are keyed by.
    Works for bring-your-own and built-in agents; None for humans, unknown ids and ambiguous matches."""
    from . import identity

    return identity.agent_id_for_user(db, user_id)


def release_spend(db: Session, spend_id: str) -> bool:
    return allowance.release_spend(db, spend_id)


def get_passport(db: Session, agent_id: str) -> dict[str, Any]:
    """The signed passport document (raises 404 if the agent does not exist)."""
    return service.build_passport(db, agent_id)


def verify_passport(doc: dict[str, Any], db: Session | None = None) -> bool:
    """With `db`: the full check (signature, dates, withdrawn, agent stopped). Without: the signature only."""
    return signing.verify(doc) if db is None else bool(service.verify(db, doc)["valid"])


def get_terms(db: Session, kind: str, subject_id: str) -> dict[str, Any] | None:
    """Published standing terms of a user, group or agent (`kind`), or None. The caller checks blocks."""
    return terms.get(db, kind, subject_id)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return service.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    """The same erasure `user.deleted` runs."""
    service.erase_user(db, user_id)
