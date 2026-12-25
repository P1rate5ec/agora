"""The overall AI limit: one ceiling a day and a month over everything Agora spends on hosted AI, whoever pays inside
Agora (member, group or the system). It is a budget scope like the others (`gateway.reserve`, reserved before the call and
settled after it), so no number of members or groups can pass it together. Admins are told once at 80% and once when
requests are refused, for each day and month.

Default US$2 a day and US$20 a month: AGORA_AI_DAILY_USD, AGORA_AI_MONTHLY_USD. A limit saved on the staff screen wins."""
from __future__ import annotations

import logging
import math
import os
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core.models import User
from agora.core.notify import notify

from .models import BudgetCounter

log = logging.getLogger("agora.agents.spendcap")
SCOPE = ("global", "all")
DAILY_USD, MONTHLY_USD = 2.0, 20.0
WARN_AT, STOP_AT = 80, 100  # percent
KIND = "agents.spend_limit"
STAFF_LINK = "/feature-queues?tab=agents"


def _money(raw: str | None, default: float) -> float:
    try:
        value = float(raw or default)
    except ValueError:
        return default
    return value if math.isfinite(value) and value >= 0 else default


def defaults() -> dict[str, Any]:
    """Money is the limit that counts here; the token numbers are what it buys at the cheapest price."""
    return {"daily_tokens": 20_000_000, "monthly_tokens": 200_000_000, "daily_usd": _money(os.environ.get("AGORA_AI_DAILY_USD"), DAILY_USD),
            "monthly_usd": _money(os.environ.get("AGORA_AI_MONTHLY_USD"), MONTHLY_USD)}


def _percent(tokens: float, usd: float, limits: dict[str, Any], period: str) -> int:
    most_tokens, most_usd = limits[f"{period}_tokens"], limits[f"{period}_usd"]
    if not most_tokens or not most_usd:
        return 0  # an admin set it to 0: AI is stopped on purpose, nobody needs telling
    return int(100 * max(tokens / most_tokens, usd / most_usd) + 1e-6)


def exhausted(db: Session) -> str | None:
    """"daily" or "monthly" when the overall limit is used up now, else None."""
    from . import runtime as rt

    limits, used = rt.budget_for(db, *SCOPE), rt.usage_totals(db, *SCOPE)
    for period, key in (("monthly", "month"), ("daily", "day")):
        if used[key]["tokens"] >= limits[f"{period}_tokens"] or used[key]["usd"] >= limits[f"{period}_usd"]:
            return period
    return None


def rearm(db: Session) -> None:
    """The limit was changed: warn again when the new one is nearly reached."""
    db.execute(update(BudgetCounter).where(BudgetCounter.scope_type == SCOPE[0]).values(alerted=0)
               .execution_options(synchronize_session=False))


def watch(db: Session | None, refused: str | None = None) -> None:
    """After a call was settled, or refused by the overall limit (`refused`: "daily" | "monthly"). Never fails the call."""
    from . import gateway

    try:
        with gateway._ledger(db) as s:
            _watch(s, refused)
    except Exception as exc:  # noqa: BLE001 - a warning must never lose a paid answer
        log.error("the AI spend warning could not be sent (%s)", type(exc).__name__)


def _watch(s: Session, refused: str | None) -> None:
    from . import gateway
    from . import runtime as rt

    limits, used = rt.budget_for(s, *SCOPE), None
    for name, key, period in zip(("daily", "monthly"), ("day", "month"), gateway._periods(), strict=True):
        row = s.execute(select(BudgetCounter.id, BudgetCounter.tokens, BudgetCounter.usd, BudgetCounter.alerted)
                        .where(BudgetCounter.scope_type == SCOPE[0], BudgetCounter.scope_id == SCOPE[1], BudgetCounter.period == period)).first()
        if row is None or row.alerted >= STOP_AT or not limits[f"{name}_usd"] or not limits[f"{name}_tokens"]:
            continue
        level = STOP_AT if refused == name else 0
        if not level and _percent(row.tokens, row.usd, limits, name) >= WARN_AT:
            used = used or rt.usage_totals(s, *SCOPE)  # the counter also holds calls still running: count what was really spent
            now = _percent(used[key]["tokens"], used[key]["usd"], limits, name)
            level = STOP_AT if now >= STOP_AT else WARN_AT if now >= WARN_AT else 0
        if level <= row.alerted:
            continue
        told = s.execute(update(BudgetCounter).where(BudgetCounter.id == row.id, BudgetCounter.alerted < level).values(alerted=level)
                         .execution_options(synchronize_session=False))
        if told.rowcount == 1:
            _tell(s, name, level, limits[f"{name}_usd"])


def _tell(s: Session, name: str, level: int, limit: float) -> None:
    what = "today" if name == "daily" else "this month"
    if level >= STOP_AT:
        title = f"Agora's AI limit for {what} is reached"
        body = f"Requests that would pass US${limit:.2f} are refused for everyone until {'midnight UTC' if name == 'daily' else 'the 1st'}."
    else:
        title, body = f"{level}% of Agora's AI limit for {what} is used", f"The limit is US${limit:.2f}. At the limit, AI stops for everyone."
    for uid in s.scalars(select(User.id).where(User.is_admin.is_(True), User.status == "active", User.is_agent.is_(False))):
        notify(s, uid, KIND, title, body, {"period": name, "percent": level, "link": STAFF_LINK})
