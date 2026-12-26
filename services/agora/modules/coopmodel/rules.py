"""The rulebook: strict parsing, defaults and the checks every piece of member text goes through."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict

from . import calc

STATEMENT = ("This is an agreement between the member groups, not a legal entity. It needs legal review before anyone relies on "
             "it, including the university data rules of each member. It is not legal advice. Agora moves no money.")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
OPEN_LICENCES = ("CC-BY-4.0", "CC0-1.0", "MIT", "Apache-2.0")
MAX_NOTICE_DAYS = 365
DEFAULT_RULEBOOK: dict[str, Any] = {
    "voting_weights": "equal",  # equal | contribution
    "admission": "council vote (action admit_member)",
    "exit": {"notice_days": 30, "data_policy": "exclude_from_future", "retain_released_shares": True},
    "ownership_basis": "contribution",  # equal | contribution (how model version shares are split)
    "licence": "custom", "licence_text": "Members may use the model for research; outside use needs a council vote.",
    "revenue_split_bps": {"reserve": 1000},  # kept by the co-op; the rest follows ownership shares
}
DESCRIPTOR_KEYS = ("rights", "description", "format", "unit", "licence", "personal_data")
PERSONAL_DATA = ("no", "yes", "unsure")


def _whole(value: Any, what: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise BadRequest(f"{what} must be a whole number from {low} to {high}")
    return value


def _section(rb: dict[str, Any], key: str, allowed: set[str]) -> dict[str, Any]:
    part = rb.get(key)
    if part is None:
        return {}
    if not isinstance(part, dict) or set(part) - allowed:
        raise BadRequest(f"{key} may only hold {', '.join(sorted(allowed))}")
    return part


def validate_rulebook(rb: dict[str, Any] | None) -> dict[str, Any]:
    rb = dict(rb or {})
    unknown = set(rb) - set(DEFAULT_RULEBOOK)
    if unknown:
        raise BadRequest("the rulebook has an unknown entry")
    out: dict[str, Any] = {**DEFAULT_RULEBOOK, **{k: v for k, v in rb.items() if k != "admission" and v is not None}}
    out["exit"] = {**DEFAULT_RULEBOOK["exit"], **_section(rb, "exit", set(DEFAULT_RULEBOOK["exit"]))}
    reserve = _section(rb, "revenue_split_bps", {"reserve"}).get("reserve", DEFAULT_RULEBOOK["revenue_split_bps"]["reserve"])
    if out["voting_weights"] not in ("equal", "contribution") or out["ownership_basis"] not in ("equal", "contribution"):
        raise BadRequest("voting_weights and ownership_basis must be equal or contribution")
    if out["exit"]["data_policy"] not in ("exclude_from_future", "purge_request"):
        raise BadRequest("exit.data_policy must be exclude_from_future or purge_request")
    if not isinstance(out["exit"]["retain_released_shares"], bool):
        raise BadRequest("exit.retain_released_shares must be true or false")
    _whole(out["exit"]["notice_days"], "exit.notice_days", 0, MAX_NOTICE_DAYS)
    out["revenue_split_bps"] = {"reserve": _whole(reserve, "revenue_split_bps.reserve", 0, calc.TOTAL_BPS)}
    if out["licence"] not in ("custom", *OPEN_LICENCES):
        raise BadRequest(f"licence must be custom or one of {', '.join(OPEN_LICENCES)}")
    out["licence_text"] = clean(out["licence_text"], "the licence text", 4000)
    if out["licence"] == "custom" and not out["licence_text"]:
        raise BadRequest("write down the terms of your own licence")
    return out


def merged(current: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """`change` on top of the rulebook in force. Entries with parts (exit, revenue split) are merged part by part."""
    out = {**current, **change}
    for key in ("exit", "revenue_split_bps"):
        if isinstance(change.get(key), dict):
            out[key] = {**(current.get(key) or {}), **change[key]}
    return out


def clean(value: Any, what: str, limit: int, *, required: bool = False) -> str:
    """Member text: trimmed, bounded and through the shared content check (which fails closed)."""
    from agora.modules.moderation import api as moderation

    if not isinstance(value, str):
        raise BadRequest(f"{what} must be text")
    s = value.strip()
    if required and not s:
        raise BadRequest(f"{what} is needed")
    if len(s) > limit:
        raise BadRequest(f"{what} can be at most {limit} characters")
    if s and not moderation.check_text(s)[0]:
        raise BadRequest(f"{what} contains words that are not allowed here")
    return s


def check_sha(value: str) -> str:
    s = value.strip().lower()
    if not HEX64.match(s):
        raise BadRequest("sha256 must be 64 hex characters")
    return s


def descriptor(raw: dict[str, Any]) -> dict[str, str]:
    """A description of the data, never the data: known short text fields only, and why the group may share it."""
    if set(raw) - set(DESCRIPTOR_KEYS):
        raise BadRequest(f"describe the data only; allowed: {', '.join(DESCRIPTOR_KEYS)}")
    out = {k: clean(v, k.replace("_", " "), 500) for k, v in raw.items() if v not in (None, "")}
    if not out.get("rights"):
        raise BadRequest("say why your group may share this data (rights)")
    if out.setdefault("personal_data", "unsure") not in PERSONAL_DATA:
        raise BadRequest("personal_data must be yes, no or unsure")
    return out


def limit(db: Session, user_id: str, action: str, per_day: int) -> None:
    from agora.modules.moderation import api as moderation

    if not moderation.allow_action(db, user_id, f"coopmodel.{action}", per_day, 86400):
        raise Conflict("you have done this many times today; try again tomorrow")
