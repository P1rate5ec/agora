"""Agent Allowance: a policy check that escrow/payments call before an agent-initiated deal. No money moves here."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow
from agora.core.models import User

from . import approvals, identity
from . import purposes as _purposes
from .models import Allowance, SpendRecord
from .upsert import get_or_create

MAX_AMOUNT = 10**12  # minor units; anything above is rejected as nonsense
MAX_LIMIT = 10**10
ID_LEN = 64


def _limit(v: object, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > MAX_LIMIT:
        raise BadRequest(f"{name} must be an integer between 0 and {MAX_LIMIT}")
    return v


def set_allowance(db: Session, owner_id: str, agent_id: str, *, per_tx_minor: int, per_day_minor: int, per_month_minor: int,
                  purposes: list[str], counterparties: list[str] | None = None, currency: str = "CAD", enabled: bool = True) -> Allowance:
    info = identity.owned(db, owner_id, agent_id)
    if enabled and info["status"] != "active":
        raise BadRequest("this agent has been stopped, so it cannot have an allowance")
    tx, day, month = _limit(per_tx_minor, "per_tx_minor"), _limit(per_day_minor, "per_day_minor"), _limit(per_month_minor, "per_month_minor")
    if tx > day or day > month:
        raise BadRequest("limits must satisfy per_tx <= per_day <= per_month")
    cur = currency.strip().upper()
    if not _purposes.CURRENCY.match(cur):
        raise BadRequest("currency must be a three-letter code such as USD")
    allowed = sorted({str(p).strip() for p in purposes if str(p).strip()})
    if any(len(p) > ID_LEN for p in allowed):
        raise BadRequest(f"a purpose has at most {ID_LEN} characters")
    if any(_purposes.currency_in(p) not in (None, cur) for p in allowed):
        raise BadRequest("every purpose must be in the allowance's own currency")
    people = sorted({str(c).strip() for c in counterparties if str(c).strip()}) if counterparties is not None else None
    if people and any(len(c) > ID_LEN for c in people):
        raise BadRequest("not a member")
    row = get_or_create(db, Allowance, {"agent_id": agent_id}, {"owner_id": owner_id})
    row.owner_id = owner_id
    row.per_tx_minor, row.per_day_minor, row.per_month_minor = tx, day, month
    row.purposes, row.currency, row.enabled, row.counterparties = allowed, cur, enabled, people
    db.flush()
    return row


def _window_starts(now: datetime) -> tuple[datetime, datetime]:
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return day0, day0.replace(day=1)


def _window_sums(db: Session, agent_id: str, currency: str, now: datetime) -> tuple[int, int]:
    """(today, this month), in the allowance's currency. A spend whose currency is unknown counts as if it were in it:
    that can only make the limit tighter. Other currencies cannot be added up; they always need the owner's approval."""
    def total(since: datetime) -> int:
        return int(db.execute(select(func.coalesce(func.sum(SpendRecord.amount_minor), 0)).where(
            SpendRecord.agent_id == agent_id, SpendRecord.released.is_(False), SpendRecord.created_at >= since,
            SpendRecord.currency.in_((currency, "")))).scalar_one())

    day0, month0 = _window_starts(now)
    return total(day0), total(month0)


def _deny(why: str) -> dict[str, Any]:
    return {"allowed": False, "reason": why, "needs_human": False}


def lock_agent(db: Session, agent_id: str) -> None:
    """One spend decision at a time per agent, whether or not it has an allowance row: check-then-reserve cannot
    interleave. An advisory lock on Postgres; on SQLite any UPDATE takes the database's write lock."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"passport.spend:{agent_id}"})
    else:
        db.execute(update(Allowance).where(Allowance.agent_id == agent_id).values(enabled=Allowance.enabled)
                   .execution_options(synchronize_session=False))


def _agents_paused(db: Session) -> bool:
    try:
        from agora.modules.agents.gateway import agents_paused
    except ImportError:
        return False
    return agents_paused(db)


def authorize_spend(db: Session, agent_id: str, amount_minor: int, purpose: str, counterparty_id: str | None,
                    approval_id: str | None = None, currency: str | None = None) -> dict[str, Any]:
    """Policy check. On allow, the amount is reserved against the day and month windows (release with `release_spend`).

    Returns {"allowed", "reason", "needs_human", "spend_id"? , "approval_id"?}. Over the limit, in another currency or
    outside the purposes, a pending human approval is created. After the owner approves it, the same request goes
    through once, whether or not the caller names the `approval_id`. `currency` defaults to the one inside an escrow
    purpose; callers whose purpose does not name one should pass it.
    """
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        return _deny("amount must be an integer in minor units")
    if amount_minor <= 0:
        return _deny("amount must be positive")
    if amount_minor > MAX_AMOUNT:
        return _deny("amount is out of range")
    purpose, cp = str(purpose or "").strip(), str(counterparty_id or "").strip()
    if len(purpose) > ID_LEN or len(cp) > ID_LEN:
        return _deny("purpose or counterparty is too long")
    named = _purposes.currency_in(purpose)
    cur = str(currency or named or "").strip().upper()
    if (cur and not _purposes.CURRENCY.match(cur)) or (named and cur != named):
        return _deny("currency does not match the purpose")
    lock_agent(db, agent_id)
    info = identity.resolve(db, agent_id, fresh=True)
    if info is None or info["status"] != "active":
        return _deny("agent not found or revoked")
    if not info["owner_id"]:
        return _deny("system agents cannot spend")
    if _agents_paused(db):
        return _deny("AI agents are paused on this server")
    owner = db.get(User, info["owner_id"])
    if owner is None or not owner.adult_confirmed:
        return _deny("the owner cannot use paid features")
    if cp and identity.is_blocked(db, info["owner_id"], cp):
        return _deny("counterparty not available")
    want = {"amount_minor": amount_minor, "currency": cur, "purpose": purpose, "counterparty_id": cp}
    if approval_id:
        why = approvals.check_approved(db, info, approval_id, want)
        return _deny(why) if why else _reserve(db, info, want, "approved by the owner", approval_id)
    row = db.execute(select(Allowance).where(Allowance.agent_id == agent_id).with_for_update()
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    why = _outside(db, row, want)
    if not why:
        return _reserve(db, info, want, "within allowance")
    ready = approvals.find_approved(db, info, want)
    if ready:
        return _reserve(db, info, want, "approved by the owner", ready)
    return approvals.request(db, info, want, f"{why}: a human must approve")


def _outside(db: Session, row: Allowance | None, want: dict[str, Any]) -> str:
    """Why the allowance does not cover this payment, or ""."""
    if row is None or not row.enabled:
        return "no active allowance"
    amount, cur = want["amount_minor"], want["currency"]
    if cur and cur != row.currency:
        return f"the allowance is in {row.currency}, not {cur}"
    if want["purpose"] not in (row.purposes or []):
        return "purpose not allowed"
    if row.counterparties is not None and want["counterparty_id"] not in row.counterparties:
        return "counterparty not allowed"
    if amount > row.per_tx_minor:
        return "above the per-transaction limit"
    day, month = _window_sums(db, row.agent_id, row.currency, utcnow())
    if day + amount > row.per_day_minor:
        return "above the daily limit"
    if month + amount > row.per_month_minor:
        return "above the monthly limit"
    return ""


def _reserve(db: Session, info: dict[str, Any], want: dict[str, Any], why: str, approval_id: str | None = None) -> dict[str, Any]:
    rec = SpendRecord(agent_id=info["agent_id"], owner_id=info["owner_id"], approval_id=approval_id, **want)
    try:
        with db.begin_nested():
            db.add(rec)
            db.flush()
    except IntegrityError:  # approval_id is unique: somebody used it in the meantime
        return _deny("approval already used")
    return {"allowed": True, "reason": why, "needs_human": False, "spend_id": rec.id}


def release_spend(db: Session, spend_id: str) -> bool:
    """The deal fell through: give the reserved amount back to the windows. True exactly once per reservation."""
    res = db.execute(update(SpendRecord).where(SpendRecord.id == spend_id, SpendRecord.released.is_(False))
                     .values(released=True, released_at=utcnow()).execution_options(synchronize_session="fetch"))
    db.flush()
    return res.rowcount == 1


def release_by_owner(db: Session, owner_id: str, agent_id: str, spend_id: str) -> dict[str, Any]:
    """The owner gives an amount back themselves, for a deal that never happened and whose module did not say so."""
    identity.owned(db, owner_id, agent_id)
    rec = db.get(SpendRecord, spend_id)
    if rec is None or rec.agent_id != agent_id or rec.owner_id != owner_id:
        raise NotFound("payment not found")
    release_spend(db, spend_id)
    return get_allowance(db, owner_id, agent_id) or {}


def list_spends(db: Session, owner_id: str, agent_id: str, limit: int, offset: int) -> list[dict[str, Any]]:
    identity.owned(db, owner_id, agent_id)
    rows = db.execute(select(SpendRecord).where(SpendRecord.agent_id == agent_id, SpendRecord.owner_id == owner_id)
                      .order_by(SpendRecord.created_at.desc(), SpendRecord.id).limit(limit).offset(offset)).scalars().all()
    names = identity.names_for(db, owner_id, {r.counterparty_id for r in rows})
    day0, month0 = _window_starts(utcnow())
    return [{"id": r.id, "amount_minor": r.amount_minor, "currency": r.currency, "purpose": r.purpose,
             "purpose_label": _purposes.label(r.purpose), "to_name": names.get(r.counterparty_id), "at": r.created_at,
             "approved_by_you": r.approval_id is not None, "released": r.released, "released_at": r.released_at,
             "counts_today": not r.released and (approvals.aware(r.created_at) or day0) >= day0,
             "counts_this_month": not r.released and (approvals.aware(r.created_at) or month0) >= month0} for r in rows]


def get_allowance(db: Session, owner_id: str, agent_id: str) -> dict[str, Any] | None:
    row = db.execute(select(Allowance).where(Allowance.agent_id == agent_id, Allowance.owner_id == owner_id)).scalar_one_or_none()
    return None if row is None else describe(db, owner_id, row)


def describe(db: Session, owner_id: str, row: Allowance) -> dict[str, Any]:
    now = utcnow()
    day, month = _window_sums(db, row.agent_id, row.currency, now)
    day0, month0 = _window_starts(now)
    left_month = max(0, row.per_month_minor - month)
    names = identity.names_for(db, owner_id, set(row.counterparties or []))
    return {"agent_id": row.agent_id, "currency": row.currency, "per_tx_minor": row.per_tx_minor, "per_day_minor": row.per_day_minor,
            "per_month_minor": row.per_month_minor, "purposes": row.purposes, "counterparties": row.counterparties,
            "enabled": row.enabled, "spent_today_minor": day, "spent_month_minor": month,
            "left_today_minor": min(max(0, row.per_day_minor - day), left_month), "left_month_minor": left_month,
            "day_resets_at": day0 + timedelta(days=1), "month_resets_at": (month0 + timedelta(days=32)).replace(day=1),
            "purpose_labels": [_purposes.label(p) for p in row.purposes or []],
            "people": None if row.counterparties is None else [{"user_id": c, "name": names[c]} for c in row.counterparties if c]}
