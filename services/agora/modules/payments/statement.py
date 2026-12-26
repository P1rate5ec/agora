"""What a wallet did: the statement (running balance, filters, pages, CSV) and the list of top-ups."""
from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest

from . import ledger
from .currencies import EXPONENT
from .models import Checkout, LedgerEntry, LedgerTransaction, Wallet, WebhookInbox
from .returns import kept_minor

KINDS = ("credit", "charge", "transfer", "refund", "chargeback")
MAX_PAGE = 200
MAX_CSV_ROWS = 50_000


def _day(value: date | None, end: bool) -> datetime | None:
    if value is None:
        return None
    return datetime.combine(value + timedelta(days=1 if end else 0), time.min, tzinfo=UTC)


def _rows(wallet_id: str):
    """Every entry of the wallet with the balance right after it (computed over ALL entries, before any filter)."""
    e, t = LedgerEntry, LedgerTransaction
    return (select(e.id.label("entry_id"), t.id.label("transaction_id"), t.kind.label("kind"),
                   e.amount_minor.label("amount_minor"), e.currency.label("currency"), e.memo.label("memo"),
                   t.source.label("source"), e.created_at.label("created_at"),
                   func.sum(e.amount_minor).over(order_by=(e.created_at, e.id)).label("balance_after_minor"))
            .join(t, t.id == e.transaction_id).where(e.account == ledger.wallet_account(wallet_id)).subquery())


def _filtered(wallet_id: str, kind: str | None, direction: str | None, since: date | None, until: date | None):
    q = _rows(wallet_id)
    stmt = select(q)
    if kind:
        stmt = stmt.where(q.c.kind == kind)
    if direction:
        stmt = stmt.where(q.c.amount_minor > 0 if direction == "in" else q.c.amount_minor < 0)
    if since:
        stmt = stmt.where(q.c.created_at >= _day(since, False))
    if until:
        stmt = stmt.where(q.c.created_at < _day(until, True))
    return q, stmt


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _entry(r: Any) -> dict:
    return {**dict(r), "amount_minor": int(r["amount_minor"]), "balance_after_minor": int(r["balance_after_minor"]),
            "created_at": _aware(r["created_at"]).isoformat()}


def page(db: Session, wallet_id: str, kind: str | None = None, direction: str | None = None, since: date | None = None,
         until: date | None = None, cursor: str | None = None, limit: int = 50) -> dict:
    """Newest first. `next_cursor` continues after the last entry; new entries never shift the pages behind it."""
    if since and until and since > until:
        raise BadRequest("the first day must not be after the last day")
    q, stmt = _filtered(wallet_id, kind, direction, since, until)
    inner = stmt.subquery()
    total_in, total_out, count = db.execute(select(
        func.coalesce(func.sum(inner.c.amount_minor).filter(inner.c.amount_minor > 0), 0),
        func.coalesce(func.sum(inner.c.amount_minor).filter(inner.c.amount_minor < 0), 0), func.count())
        .select_from(inner)).one()
    if cursor:
        last = db.execute(select(LedgerEntry.created_at, LedgerEntry.id).where(
            LedgerEntry.id == cursor, LedgerEntry.account == ledger.wallet_account(wallet_id))).first()
        if last is None:
            raise BadRequest("unknown page")
        stmt = stmt.where(or_(q.c.created_at < last[0], (q.c.created_at == last[0]) & (q.c.entry_id < last[1])))
    n = min(max(limit, 1), MAX_PAGE)
    rows = db.execute(stmt.order_by(q.c.created_at.desc(), q.c.entry_id.desc()).limit(n + 1)).mappings().all()
    return {"entries": [_entry(r) for r in rows[:n]], "next_cursor": rows[n - 1]["entry_id"] if len(rows) > n else None,
            "count": int(count), "in_minor": int(total_in), "out_minor": -int(total_out)}


def _cell(text: str) -> str:
    """Spreadsheets run a cell that starts like a formula; memos hold text other people wrote."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _decimal(amount: int, currency: str) -> str:
    exp = EXPONENT.get(currency, 2)
    if exp == 0:
        return str(amount)
    whole, frac = divmod(abs(amount), 10**exp)
    return f"{'-' if amount < 0 else ''}{whole}.{frac:0{exp}d}"


def as_csv(db: Session, w: Wallet, kind: str | None = None, direction: str | None = None, since: date | None = None,
           until: date | None = None) -> str:
    q, stmt = _filtered(w.id, kind, direction, since, until)
    out = io.StringIO()
    wr = csv.writer(out)
    wr.writerow(["date_utc", "type", "amount", "currency", "balance_after", "note", "transaction_id"])
    for r in db.execute(stmt.order_by(q.c.created_at, q.c.entry_id).limit(MAX_CSV_ROWS)).mappings():
        wr.writerow([_aware(r["created_at"]).strftime("%Y-%m-%d %H:%M:%S"), r["kind"],
                     _decimal(int(r["amount_minor"]), w.currency), w.currency,
                     _decimal(int(r["balance_after_minor"]), w.currency), _cell(r["memo"] or ""), r["transaction_id"]])
    return out.getvalue()


# ---- top-ups

def held_checkouts(db: Session, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    return set(db.execute(select(WebhookInbox.checkout_id).where(WebhookInbox.checkout_id.in_(ids),
                                                                 WebhookInbox.status == "held")).scalars())


def topup_state(c: Checkout, held: bool) -> str:
    """waiting | paid | not_completed | refunded | partly_refunded | disputed | under_review."""
    if held:
        return "under_review"
    if int(c.disputed_minor or 0) > 0:
        return "disputed"
    if c.status == "refunded":
        return "refunded"
    if c.status == "paid":
        return "partly_refunded" if kept_minor(c) < c.amount_minor else "paid"
    return "not_completed" if c.status == "expired" else "waiting"


def topup_dict(c: Checkout, viewer_id: str, held: bool) -> dict:
    """A top-up as `viewer_id` may see it. Who paid is shown to the payer, and for shares of a split plan (the group
    sees who paid those anyway); any other group top-up is "a member". The payment page's link is the payer's only."""
    mine = c.payer_user_id == viewer_id
    state = topup_state(c, held)
    return {"checkout_id": c.id, "wallet_id": c.wallet_id, "amount_minor": c.amount_minor, "currency": c.currency,
            "method": c.method, "state": state, "status": c.status, "refunded_minor": int(c.refunded_minor or 0),
            "disputed_minor": int(c.disputed_minor or 0), "dispute_state": c.dispute_state or "", "mine": mine,
            "payer_user_id": c.payer_user_id if mine or c.contribution_id else None,
            "contribution_id": c.contribution_id, "simulated": c.provider == "fake",
            "url": c.url if mine and state == "waiting" else None, "created_at": _aware(c.created_at).isoformat()}


def topups(db: Session, wallet_id: str, viewer_id: str, limit: int = 50, only_mine: bool = False) -> list[dict]:
    stmt = select(Checkout).where(Checkout.wallet_id == wallet_id)
    if only_mine:
        stmt = stmt.where(Checkout.payer_user_id == viewer_id)
    rows = db.execute(stmt.order_by(Checkout.created_at.desc(), Checkout.id).limit(min(max(limit, 1), 200))).scalars().all()
    held = held_checkouts(db, [c.id for c in rows])
    return [topup_dict(c, viewer_id, c.id in held) for c in rows]
