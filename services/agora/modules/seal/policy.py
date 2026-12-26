"""Release rules. A rule is evaluated from the stored row only, so nobody can open a seal by asking differently.

- all_of: every approver has approved (and `not_before` has passed, when set). No approvers + not_before = a date rule.
- k_of_n: at least k approvers have approved (and `not_before` has passed).
- inactivity: the owner has not checked in for `inactive_days`. It opens only after a warning to the owner at least
  WARN_GRACE_DAYS earlier, so a stopped job or a server that was off never opens a seal by surprise.
Released is final: `released_at` is written once and is never recomputed away.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

TYPES = ("all_of", "k_of_n", "inactivity")
MAX_PEOPLE = 20
MIN_INACTIVE_DAYS, MAX_INACTIVE_DAYS = 14, 3650
WARN_BEFORE_DAYS, WARN_GRACE_DAYS = 7, 3
GONE = "deleted-"  # prefix of the placeholder that replaces an approver whose account was deleted


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


def parse_time(value: Any) -> datetime:
    """ISO time; a time without a zone is read as UTC (older rows may hold one)."""
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise ValueError("not_before must be an ISO date and time") from exc
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def _ids(value: Any, name: str) -> list[str]:
    if value in (None, ""):
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and 0 < len(v) <= 128 for v in value):
        raise ValueError(f"release_policy.{name} must be a list of member ids")
    out = list(dict.fromkeys(value))
    if len(out) > MAX_PEOPLE:
        raise ValueError(f"release_policy.{name} may list at most {MAX_PEOPLE} people")
    return out


def _int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"release_policy.{name} must be a whole number")  # noqa: TRY004 - bad input, reported as 422
    return value


def normalize(policy: dict | None, now: datetime | None = None) -> dict | None:
    if not policy:
        return None
    if not isinstance(policy, dict):
        raise ValueError("release_policy must be an object")  # noqa: TRY004
    ptype = policy.get("type", "all_of")
    if ptype not in TYPES:
        raise ValueError("release_policy.type must be all_of, k_of_n or inactivity")
    approvers, recipients = _ids(policy.get("approvers"), "approvers"), _ids(policy.get("recipients"), "recipients")
    nb = policy.get("not_before")
    out: dict[str, Any] = {"type": ptype, "approvers": approvers, "k": len(approvers),
                           "not_before": iso(parse_time(nb)) if nb else None}
    if ptype == "k_of_n":
        out["k"] = _int(policy["k"], "k") if policy.get("k") is not None else len(approvers)
        if not 1 <= out["k"] <= len(approvers):
            raise ValueError("release_policy.k must be between 1 and the number of approvers")
    if ptype == "inactivity":
        days = _int(policy.get("inactive_days"), "inactive_days")
        if not MIN_INACTIVE_DAYS <= days <= MAX_INACTIVE_DAYS:
            raise ValueError(f"release_policy.inactive_days must be {MIN_INACTIVE_DAYS} to {MAX_INACTIVE_DAYS}")
        if approvers or nb:
            raise ValueError("an inactivity rule takes only recipients and inactive_days")
        if not recipients:
            raise ValueError("an inactivity rule needs at least one recipient")
        out.update(inactive_days=days, last_check_in=iso(now or datetime.now(UTC)), warned_at=None)
    elif not approvers and not nb:
        raise ValueError("release_policy needs approvers or not_before")
    if recipients:
        out["recipients"] = recipients
    return out


def due_at(pol: dict) -> datetime | None:
    """When an inactivity rule opens if the owner stays away; None for other rules."""
    if pol.get("type") != "inactivity":
        return None
    return parse_time(pol["last_check_in"]) + timedelta(days=int(pol["inactive_days"]))


def warn_due(pol: dict, now: datetime) -> bool:
    due = due_at(pol)
    return due is not None and not pol.get("warned_at") and now >= due - timedelta(days=WARN_BEFORE_DAYS)


def satisfied(pol: dict | None, approvals: list | None, now: datetime) -> bool:
    if not pol:
        return False
    if pol.get("type") == "inactivity":
        due, warned = due_at(pol), pol.get("warned_at")
        return bool(due and warned and now >= due and now >= parse_time(warned) + timedelta(days=WARN_GRACE_DAYS))
    nb = pol.get("not_before")
    if nb and now < parse_time(nb):
        return False
    approvers = set(pol.get("approvers") or [])
    approved = {a["user_id"] for a in approvals or []} & approvers
    need = len(approvers) if pol["type"] == "all_of" else int(pol.get("k") or 0)
    if not approvers:
        return bool(nb)
    return len(approved) >= max(need, 1)


def audience(pol: dict | None) -> set[str]:
    """Who may open a member's stored content once released: approvers and recipients."""
    return set((pol or {}).get("approvers") or []) | set((pol or {}).get("recipients") or [])
