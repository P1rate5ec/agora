"""Functions other modules may call. See README.md. Errors are agora.core.errors HTTP exceptions."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import cleanup, policy, service


def submit_package(db: Session, requester_id: str, owner_group_id: str, title: str, code_sha256: str,
                   manifest: dict, data_ref: str = "", description: str = "") -> dict:
    """Seal and submit an analysis package for another group's data. Status "submitted"."""
    p = service.submit(db, requester_id, owner_group_id, title, code_sha256, manifest, data_ref, description)
    return service.package_dict(db, p, "requester")


def package_status(db: Session, package_id: str) -> dict:
    """Status without unreleased rows (requester view)."""
    return service.package_dict(db, service.get_package(db, package_id), "requester")


def released_result(db: Session, package_id: str) -> dict | None:
    """The released results table {"columns", "rows", "sha256", "seal_id"} or None."""
    p = service.get_package(db, package_id)
    for r in service.results_of(db, p):
        if r.status == "released":
            return {"columns": r.columns, "rows": r.rows, "sha256": r.sha256, "seal_id": r.seal_id}
    return None


def validate_manifest(manifest: dict) -> tuple[dict, list[str]]:
    return policy.validate_manifest(manifest)


def expire_due(db: Session) -> int:
    """Job: end packages whose current step took too long; delete their code and unreleased rows."""
    return cleanup.expire_due(db)


def sweep_code(db: Session) -> int:
    """Job: delete stored code archives that no open package needs."""
    return cleanup.sweep_code(db)


def export_user_data(db: Session, user_id: str) -> dict:
    return cleanup.export_user(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    cleanup.delete_user(db, user_id)


PERIODIC_JOBS = [("travelinganalysis.expire_due", expire_due, 3600), ("travelinganalysis.sweep_code", sweep_code, 3600)]

__all__ = ["delete_user_data", "expire_due", "export_user_data", "package_status", "released_result",
           "submit_package", "sweep_code", "validate_manifest"]
