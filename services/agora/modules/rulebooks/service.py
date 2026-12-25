"""Rulebook templates, parameter checks, exact share splitting and small shared helpers."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import Group

from .models import Rulebook

STATEMENT = ("A rulebook is an agreement between the members of this group about default shares. It is not law, not "
             "legal advice, and it cannot override the rights of a university, employer or funder (for example an "
             "employment contract or a grant agreement). Defaults are suggestions every member can object to.")
GOV_ACTION = "rulebook_adopt"
TOTAL = 10000
EXIT_RULES = ("keep_existing", "existing_only")
# The contribution ledger's kinds (a test keeps the two lists equal).
KINDS = ("idea", "data", "code", "writing", "analysis", "review", "funding", "supervision", "other")
MAX_WEIGHT = 100
COMMON_PARAMS = ("objection_days", "exit_rule", "notice")
TEMPLATES: dict[str, dict[str, Any]] = {
    "equal": {"name": "Equal shares", "summary": "Every current human member gets an equal share.", "params": []},
    "by_contribution": {"name": "By contribution", "summary": "Shares follow counted contribution-ledger entries "
                        "(optionally weighted by kind). An AI agent's share goes to its owner.",
                        "params": ["kind_weights"]},
    "lab_owned": {"name": "Lab-owned with named inventors", "summary": "The lab or institution holds the claim; "
                  "people who did the work are listed as named inventors/contributors and must confirm.",
                  "params": ["lab_name"]},
    "funder_first": {"name": "Funder or employer first", "summary": "A funder/employer takes a fixed share, the "
                     "rest is split by contribution; the notice explains the funder's terms.",
                     "params": ["funder_name", "funder_bps", "kind_weights"]},
}


def _int(value: Any, name: str, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise ValueError(f"{name} must be a whole number from {low} to {high}")
    return value


def _text(value: Any, name: str, limit: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text")  # noqa: TRY004 - the router answers 422
    out = value.strip()
    if len(out) > limit:
        raise ValueError(f"{name} is too long (at most {limit} characters)")
    check_text(out)
    return out


def check_text(value: str) -> None:
    """ValueError when the moderation filter refuses the text."""
    if not value:
        return
    from agora.modules.moderation import api as moderation_api

    allowed, _reasons = moderation_api.check_text(value)
    if not allowed:
        raise ValueError("this text is not allowed")


def validate(template: str, params: dict | None) -> dict:
    """The stored form of a proposal's settings. Everything is checked here, at proposal time."""
    if template not in TEMPLATES:
        raise ValueError(f"template must be one of {', '.join(TEMPLATES)}")
    p = dict(params or {})
    unknown = sorted(set(p) - set(COMMON_PARAMS) - set(TEMPLATES[template]["params"]))
    if unknown:
        raise ValueError(f"unknown setting for this template: {unknown[0][:40]}")
    out: dict[str, Any] = {"objection_days": _int(p.get("objection_days", 14), "objection_days", 1, 90),
                           "exit_rule": p.get("exit_rule", "keep_existing"),
                           "notice": _text(p.get("notice"), "notice", 2000)}
    if out["exit_rule"] not in EXIT_RULES:
        raise ValueError(f"exit_rule must be one of {', '.join(EXIT_RULES)}")
    if "kind_weights" in TEMPLATES[template]["params"]:
        w = p.get("kind_weights") or {}
        if not isinstance(w, dict) or not set(w) <= set(KINDS):
            raise ValueError(f"kind_weights keys must be among {', '.join(KINDS)}")
        out["kind_weights"] = {k: _int(v, f"the weight of {k}", 0, MAX_WEIGHT) for k, v in w.items()}
        if all(out["kind_weights"].get(k, 1) == 0 for k in KINDS):
            raise ValueError("at least one kind of work must count")
    if template == "lab_owned":
        out["lab_name"] = _text(p.get("lab_name"), "lab_name", 200)
        if not out["lab_name"]:
            raise ValueError("lab_owned needs lab_name")
    if template == "funder_first":
        out["funder_name"] = _text(p.get("funder_name"), "funder_name", 200)
        if not out["funder_name"]:
            raise ValueError("funder_first needs funder_name")
        out["funder_bps"] = _int(p.get("funder_bps"), "funder_bps", 1, TOTAL)
    return out


def split_bps(weights: dict[str, int], total: int = TOTAL) -> dict[str, int]:
    """Largest-remainder split of `total` basis points; ties broken by key. Exact and deterministic."""
    weights = {k: v for k, v in weights.items() if v > 0}
    if not weights or total <= 0:
        return {}
    s = sum(weights.values())
    base = {k: (v * total) // s for k, v in weights.items()}
    rem = total - sum(base.values())
    order = sorted(weights, key=lambda k: (-((weights[k] * total) % s), k))
    for k in order[:rem]:
        base[k] += 1
    return base


def lock_group(db: Session, group_id: str) -> Group | None:
    """Row lock (Postgres) on the group: one rulebook change or objection at a time per group."""
    q = select(Group).where(Group.id == group_id).execution_options(populate_existing=True)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()
    return db.scalars(q).first()


def with_status(db: Session, group_id: str, status: str) -> Rulebook | None:
    return db.scalars(select(Rulebook).where(Rulebook.group_id == group_id, Rulebook.status == status)
                      .execution_options(populate_existing=True)).first()


def active(db: Session, group_id: str) -> Rulebook | None:
    return with_status(db, group_id, "active")


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def link(group_id: str, **ids: str) -> dict:
    """The data of a notification: opens this group's rulebook, not the empty "choose a group" screen."""
    return {**ids, "group_id": group_id, "link": f"/rulebooks?group={group_id}"}


def to_dict(rb: Rulebook) -> dict:
    return {"id": rb.id, "group_id": rb.group_id, "template": rb.template, "template_name": TEMPLATES[rb.template]["name"],
            "summary": TEMPLATES[rb.template]["summary"], "params": rb.params, "version": rb.version,
            "status": rb.status, "proposal_id": rb.proposal_id, "proposed_by": rb.proposed_by,
            "created_at": rb.created_at.isoformat(), "statement": STATEMENT}
