"""Does the ledger still add up? A read-only check over every posting, run daily by the worker and on demand by staff.

Any row in `problems` means money is recorded wrongly and a person must look: nothing is corrected automatically.
`notes` are situations that are allowed but need a decision (a wallet below zero, money left behind by a deleted
account or an archived group).
"""
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.models import Group, User
from agora.core.notify import notify

from .models import Checkout, LedgerEntry, LedgerTransaction, Wallet

log = logging.getLogger("agora.payments")
LIST = 50  # rows named per problem


def _unbalanced(db: Session) -> list[str]:
    e, t = LedgerEntry, LedgerTransaction
    total = func.coalesce(func.sum(e.amount_minor), 0)
    q = (select(t.id).outerjoin(e, e.transaction_id == t.id).group_by(t.id, t.amount_minor)
         .having((total != 0) | (func.count(e.id) != 2)
                 | (func.coalesce(func.max(e.amount_minor), 0) != t.amount_minor)).limit(LIST))
    return list(db.execute(q).scalars())


def _stray_entries(db: Session) -> list[str]:
    e, t, w = LedgerEntry, LedgerTransaction, Wallet
    q = (select(e.id).outerjoin(t, t.id == e.transaction_id).outerjoin(w, w.id == e.wallet_id).where(
        t.id.is_(None) | (e.currency != t.currency)
        | (e.wallet_id.is_not(None) & (w.id.is_(None) | (w.currency != e.currency) | (e.account != "wallet:" + e.wallet_id)))
        | (e.wallet_id.is_(None) & e.account.like("wallet:%"))).limit(LIST))
    return list(db.execute(q).scalars())


def _checkouts(db: Session) -> list[str]:
    """Checkouts whose figures differ from what the ledger posted for them (matched on the wallet they belong to)."""
    c, t = Checkout, LedgerTransaction
    credited = (select(func.coalesce(func.sum(t.amount_minor), 0)).where(
        t.kind == "credit", t.operation == "checkout:" + c.id, t.scope == "credit:" + c.wallet_id)
        .correlate(c).scalar_subquery())
    refunded = (select(func.coalesce(func.sum(t.amount_minor), 0)).where(
        t.kind == "refund", t.operation.like("refund:" + c.id + ":%")).correlate(c).scalar_subquery())
    failed = (select(func.coalesce(func.sum(t.amount_minor), 0)).where(
        t.kind == "credit", t.operation.like("refundfail:" + c.id + ":%")).correlate(c).scalar_subquery())
    taken = (select(func.coalesce(func.sum(t.amount_minor), 0)).where(
        t.kind == "chargeback", t.operation.like("dispute:" + c.id + ":%")).correlate(c).scalar_subquery())
    back = (select(func.coalesce(func.sum(t.amount_minor), 0)).where(
        t.kind == "credit", t.operation.like("dispute:" + c.id + ":%")).correlate(c).scalar_subquery())
    settled = c.status.in_(("paid", "refunded"))
    q = select(c.id).where((settled & ((credited != c.amount_minor) | (refunded - failed != c.refunded_minor)
                                       | (taken - back != c.disputed_minor))) | (~settled & (credited != 0))).limit(LIST)
    return list(db.execute(q).scalars())


def _notes(db: Session) -> dict[str, list[dict]]:
    w, e = Wallet, LedgerEntry
    bal = func.sum(e.amount_minor)
    base = (select(w.id, w.owner_kind, w.owner_id, w.currency, bal).join(e, e.wallet_id == w.id)
            .group_by(w.id, w.owner_kind, w.owner_id, w.currency))
    row = lambda r: {"wallet_id": r[0], "owner_kind": r[1], "currency": r[3], "balance_minor": int(r[4])}
    gone = base.join(User, User.id == w.owner_id).where(w.owner_kind == "user", User.status == "deleted")
    closed = base.join(Group, Group.id == w.owner_id).where(w.owner_kind == "group", Group.status == "archived")
    return {"below_zero": [row(r) for r in db.execute(base.having(bal < 0).limit(LIST))],
            "deleted_account_with_money": [row(r) for r in db.execute(gone.having(bal != 0).limit(LIST))],
            "archived_group_with_money": [row(r) for r in db.execute(closed.having(bal != 0).limit(LIST))]}


def check(db: Session) -> dict:
    db.flush()
    problems = {"unbalanced_transactions": _unbalanced(db), "stray_entries": _stray_entries(db),
                "checkouts_off": _checkouts(db)}
    totals = {cur: int(n) for cur, n in db.execute(select(LedgerEntry.currency, func.sum(LedgerEntry.amount_minor))
                                                   .group_by(LedgerEntry.currency))}
    ok = not any(problems.values()) and not any(totals.values())
    return {"ok": ok, "problems": problems, "currency_totals": totals, "notes": _notes(db)}


def _tell_admins(db: Session) -> None:
    """Human admins, once per failed daily check: no figures, only that the books need a look."""
    for uid in db.execute(select(User.id).where(User.is_admin.is_(True), User.is_agent.is_(False),
                                                User.status == "active")).scalars().all():
        notify(db, uid, "payments.ledger_check_failed", "The daily check of the payment books found a problem",
               "Open the payments page for staff to see which records do not add up.", {"link": "/feature-queues?tab=payments"})


def run(db: Session) -> dict:
    """Worker job: only ids and counts reach the log."""
    out = check(db)
    if not out["ok"]:
        log.error("payments ledger check FAILED: %s totals=%s", {k: v[:5] for k, v in out["problems"].items() if v},
                  out["currency_totals"])
        _tell_admins(db)
    return {"ok": out["ok"], **{k: len(v) for k, v in {**out["problems"], **out["notes"]}.items()}}
