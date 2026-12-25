"""AI budgets and use in numbers a member understands."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import runtime as rt
from . import spendcap
from .models import Usage

WHO = {"owner": ("You have", "your"), "group": ("This group has", "its"), "system": ("Agora has", "its"), "global": ("Agora has", "its")}


def _percent(used: dict, tokens: float, usd: float) -> int:
    shares = [used["tokens"] / tokens if tokens else 1.0, used["usd"] / usd if usd else 1.0]
    top = max(shares)
    return min(100, max(1, round(top * 100)) if used["tokens"] else round(top * 100))


def plain(db: Session, scope_type: str, scope_id: str) -> dict:
    """{text, today_percent, month_percent, today_requests, resets_at, exhausted}. The percentage is of whichever limit
    (amount of text or cost) is closest to being reached."""
    limit, used = rt.budget_for(db, scope_type, scope_id), rt.usage_totals(db, scope_type, scope_id)
    today = _percent(used["day"], limit["daily_tokens"], limit["daily_usd"])
    month = _percent(used["month"], limit["monthly_tokens"], limit["monthly_usd"])
    day0 = rt._now().replace(hour=0, minute=0, second=0, microsecond=0)
    cond = {"owner": Usage.owner_id == scope_id, "group": Usage.group_id == scope_id}.get(
        scope_type, Usage.owner_id.is_(None) & Usage.group_id.is_(None))
    if scope_type == "global":
        cond = Usage.id.is_not(None)
    n = db.scalar(select(func.count(Usage.id)).where(cond, Usage.created_at >= day0)) or 0
    reset = (day0.replace(day=1) + timedelta(days=32)).replace(day=1) if month >= 100 else day0 + timedelta(days=1)
    have, its = WHO.get(scope_type, WHO["owner"])
    if month >= 100:
        text = f"{have} used all of {its} AI allowance for this month. It starts again on the 1st."
    elif today >= 100:
        text = f"{have} used all of {its} AI allowance for today. It starts again at midnight UTC."
    elif not n and not today:
        text = f"{have} not used AI today. {month}% of this month's allowance is used."
    else:
        text = f"{have} used {today}% of today's AI allowance ({n} request{'' if n == 1 else 's'}) and {month}% of this month's."
    out_of_all = spendcap.exhausted(db) if scope_type in ("owner", "group") and max(today, month) < 100 else None
    if out_of_all:  # the member has allowance left, but Agora as a whole has not
        reset = (day0.replace(day=1) + timedelta(days=32)).replace(day=1) if out_of_all == "monthly" else day0 + timedelta(days=1)
        text = str(rt.BudgetExceeded(out_of_all, "global").detail)
    return {"text": text, "today_percent": today, "month_percent": month, "today_requests": n,
            "resets_at": reset.isoformat(), "exhausted": today >= 100 or month >= 100 or out_of_all is not None}
